"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_discard_reversed.js.

The add-on's code is Firefox's, with one change: Firefox gives tabs.onUpdated
a title made of the URL, PAGE_TITLE_INITIAL, before the page's own. Chromium
gives only the page's title."""

from extension_test_utils import JS, FirefoxTest
from firefox.head import DIR

HTML = {'Content-Type': 'text/html'}
FILE_DUMMY = b'''<html>
<head>
<title>Dummy test page</title>
<meta http-equiv="Content-Type" content="text/html;charset=utf-8"></meta>
</head>
<body>
<p>Dummy test page</p>
<a id="link_to_example_com" href="https://example.com/#linkclick">link</a>
</body>
</html>
'''


class TabsDiscardReversedTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {f'{DIR}file_dummy.html': (200, HTML, FILE_DUMMY)}
    # Chromium's HTTPS-Upgrades would try https://example.com/ first.
    prefs = {'https_upgrades': {'policy': {'upgrades_enabled': False}}}

    def test_01_tabs_discarded_load_and_discard(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs', 'webNavigation'],
            },
            background=JS('''async function background() {
      browser.test.sendMessage("ready");

      const PAGE_URL_BEFORE = "http://example.com/initiallyDiscarded";
      const PAGE_URL =
        "http://example.com/browser/browser/components/extensions/test/browser/file_dummy.html";
      const PAGE_TITLE_BEFORE = PAGE_URL_BEFORE;
      const PAGE_TITLE = "Dummy test page";

      function assertDeepEqual(expected, actual, message) {
        browser.test.assertDeepEq(expected, actual, message);
      }

      let tab = await browser.tabs.create({
        url: PAGE_URL_BEFORE,
        discarded: true,
      });
      const TAB_ID = tab.id;
      browser.test.assertTrue(tab.discarded, "Tab initially discarded");
      browser.test.assertEq(PAGE_URL_BEFORE, tab.url, "Initial URL");
      browser.test.assertEq(PAGE_TITLE_BEFORE, tab.title, "Initial title");

      const observedChanges = {
        discarded: [],
        title: [],
        url: [],
      };
      function tabsOnUpdatedAfterLoad(tabId, changeInfo) {
        browser.test.assertEq(TAB_ID, tabId, "tabId for tabs.onUpdated");
        for (let [prop, value] of Object.entries(changeInfo)) {
          observedChanges[prop].push(value);
        }
      }
      browser.tabs.onUpdated.addListener(tabsOnUpdatedAfterLoad, {
        properties: ["discarded", "url", "title"],
      });

      // Load new URL to transition from discarded:true to discarded:false.
      await new Promise(resolve => {
        browser.webNavigation.onCompleted.addListener(details => {
          browser.test.assertEq(TAB_ID, details.tabId, "onCompleted for tab");
          browser.test.assertEq(PAGE_URL, details.url, "URL ater load");
          resolve();
        });
        browser.tabs.update(TAB_ID, { url: PAGE_URL });
      });
      assertDeepEqual(
        [false],
        observedChanges.discarded,
        "changes to tab.discarded after update"
      );
      // TODO bug 1669356: the tabs.onUpdated events should only see the
      // requested URL and its title. However, the current implementation
      // reports several events (including url/title "changes") as part of
      // "restoring" the lazy browser prior to loading the requested URL.

      let expectedUrlChanges = [PAGE_URL_BEFORE, PAGE_URL];
      if (observedChanges.url.length === 1) {
        // Except when SHIP is enabled, which turns this into a race,
        // so sometimes only the final URL is seen (see bug 1696815#c22).
        expectedUrlChanges = [PAGE_URL];
      }

      assertDeepEqual(
        expectedUrlChanges,
        observedChanges.url,
        "changes to tab.url after update"
      );
      assertDeepEqual(
        [PAGE_TITLE],
        observedChanges.title,
        "changes to tab.title after update"
      );

      tab = await browser.tabs.get(TAB_ID);
      browser.test.assertFalse(tab.discarded, "tab.discarded after load");
      browser.test.assertEq(PAGE_URL, tab.url, "tab.url after load");
      browser.test.assertEq(PAGE_TITLE, tab.title, "tab.title after load");

      // Reset counters.
      observedChanges.discarded.length = 0;
      observedChanges.title.length = 0;
      observedChanges.url.length = 0;

      // Transition from discarded:false to discarded:true
      await browser.tabs.discard(TAB_ID);
      assertDeepEqual(
        [true],
        observedChanges.discarded,
        "changes to tab.discarded after discard"
      );
      assertDeepEqual([], observedChanges.url, "tab.url not changed");
      assertDeepEqual([], observedChanges.title, "tab.title not changed");

      tab = await browser.tabs.get(TAB_ID);
      browser.test.assertTrue(tab.discarded, "tab.discarded after discard");
      browser.test.assertEq(PAGE_URL, tab.url, "tab.url after discard");
      browser.test.assertEq(PAGE_TITLE, tab.title, "tab.title after discard");

      await browser.tabs.remove(TAB_ID);
      browser.test.sendMessage("done");
    }'''))

        extension.startup()
        extension.await_message('ready')
        extension.await_message('done')
        extension.unload()
