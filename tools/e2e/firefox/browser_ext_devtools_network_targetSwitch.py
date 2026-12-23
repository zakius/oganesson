"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_devtools_network_targetSwitch.js.

about:robots, a page in Firefox's main process, is http://example.org/ here, a
page in another process too: Chromium runs no add-on in the DevTools of the
browser's own pages."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_devtools

MAIN_PROCESS_PAGE = 'http://example.org/'
CONTENT_PROCESS_PAGE = 'http://example.com/'


class DevToolsNetworkTargetSwitchTest(FirefoxTest):
    hosts = ('mochi.test', 'example.com', 'example.org')
    routes = head_devtools.ROUTES

    def test_network_after_target_switch(self):
        tab = self.open_tab(CONTENT_PROCESS_PAGE)

        extension = self.load_extension(
            manifest={'devtools_page': 'devtools_page.html'},
            files={
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_page.js': JS('''async function devtools_page() {
                  browser.devtools.network.onNavigated.addListener(url => {
                    browser.test.sendMessage("network-onNavigated", url);
                  });

                  browser.test.sendMessage("devtools-page-loaded");
                }'''),
            })
        extension.startup()

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools-page-loaded')

        for url in (MAIN_PROCESS_PAGE, CONTENT_PROCESS_PAGE):
            head_devtools.navigate_to_with_devtools_open(self, toolbox, tab, url)
            self.is_(extension.await_message('network-onNavigated'), url,
                     'devtools.network.onNavigated works correctly')

        extension.unload()
        toolbox.close()
        self.browser.close_target(tab)
