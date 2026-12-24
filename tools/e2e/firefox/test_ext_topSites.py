"""Port of Firefox's
browser/components/extensions/test/xpcshell/test_ext_topSites.js.

The add-ons' code is Firefox's, as it is. PlacesUtils.history.insert() is
history.addUrl() of another add-on of this file's own. Its visits are typed
ones, the kind that this browser counts for top sites, and each site has fewer
visits than the one before, which gives them their order. A site without an
icon has `favicon` null, where Firefox leaves it out.

Left out:
- The old visit that Firefox's own threshold hides.
- Blocked sites and icons, which the test sets with Firefox's internals.
- test_topSites_complete: pinned sites and search shortcuts, which this new tab
  page doesn't have.
"""

import json
import time

from extension_test_utils import JS, FirefoxTest
from harness import wait_for


class TopSitesTest(FirefoxTest):

    def test_01_top_sites(self):
        # Stick a couple sites into history.
        visits = []
        for i in range(2):
            visits.append({'url': f'http://example{i}.com/', 'title': f'visit{i}'})
            visits.append({'url': f'http://www.example{i}.com/foobar', 'title': f'visit{i}-www'})
        now = int(time.time() * 1000)
        details = [{**site, 'transition': 'typed', 'visitTime': now - 1000 * (10 * i + j + 1)}
                   for i, site in enumerate(visits) for j in range(6 - i)]
        places = self.load_extension(
            manifest={'permissions': ['history']},
            background=f"""(async () => {{
              for (const details of {json.dumps(details)}) {{
                await browser.history.addUrl(details);
              }}
              browser.test.sendMessage("visited");
            }})();""")
        places.startup()
        places.await_message('visited')

        # Test that results from all providers are returned by default.
        extension = self.load_extension(
            manifest={
                'permissions': ['topSites'],
            },
            background=JS('''function background() {
      browser.test.onMessage.addListener(async options => {
        let sites = await browser.topSites.get(options);
        browser.test.sendMessage("sites", sites);
      });
    }'''))

        extension.startup()

        def get_sites(*options):
            extension.send_message(*options)
            return extension.await_message('sites')

        visits = [{'type': 'url', **site, 'favicon': None} for site in visits]
        wait_for(lambda: len(get_sites({'onePerDomain': False})) == len(visits),
                 what='the top sites')

        self.is_(get_sites(), [visits[0], visits[2]], 'got topSites default')
        self.is_(get_sites({'onePerDomain': False}), visits, 'got topSites all links')
        self.is_(len(get_sites({'limit': 1, 'includeBlocked': True})), 1, 'limit 1 topSite')

        extension.unload()
        places.unload()
