"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_devtools_inspectedWindow_targetSwitch.js.

about:robots, a page in Firefox's main process, is http://example.org/ here, a
page in another process too: Chromium runs no add-on in the DevTools of the
browser's own pages."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_devtools

MAIN_PROCESS_PAGE = 'http://example.org/'
CONTENT_PROCESS_PAGE = 'data:text/html,%3Ctitle%3Econtent%20process%20page%3C/title%3E'
CONTENT_PROCESS_PAGE2 = 'http://example.com/'


class DevToolsInspectedWindowTargetSwitchTest(FirefoxTest):
    hosts = ('mochi.test', 'example.com', 'example.org')
    routes = head_devtools.ROUTES

    def test_inspectedWindow_after_target_switch(self):
        tab = self.open_tab(CONTENT_PROCESS_PAGE)

        extension = self.load_extension(
            manifest={'devtools_page': 'devtools_page.html'},
            files={
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_page.js': JS('''async function devtools_page() {
                  browser.test.onMessage.addListener(async message => {
                    if (message === "inspectedWindow-reload-request") {
                      browser.devtools.inspectedWindow.reload();
                    } else if (message === "inspectedWindow-tabId-request") {
                      browser.test.sendMessage(
                        "inspectedWindow-tabId-response",
                        browser.devtools.inspectedWindow.tabId
                      );
                    } else {
                      browser.test.fail(`Unexpected test message received: ${message}`);
                    }
                  });

                  browser.test.sendMessage("devtools-page-loaded");
                }'''),
            })
        extension.startup()

        def assert_inspected_window():
            """assertInspectedWindow()."""
            head_devtools.wait_reload(
                tab, lambda: extension.send_message('inspectedWindow-reload-request'))

        def current_tab_id():
            extension.send_message('inspectedWindow-tabId-request')
            return extension.await_message('inspectedWindow-tabId-response')

        def navigate_to(url):
            original_tab_id = current_tab_id()
            head_devtools.navigate_to_with_devtools_open(self, toolbox, tab, url)
            self.is_(current_tab_id(), original_tab_id,
                     'inspectWindow.tabId is not changed even when navigating to a page running '
                     'on another process.')

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools-page-loaded')

        # Check whether inspectedWindow works on content process page.
        assert_inspected_window()

        for page in (MAIN_PROCESS_PAGE, CONTENT_PROCESS_PAGE, CONTENT_PROCESS_PAGE2):
            navigate_to(page)
            assert_inspected_window()

        extension.unload()
        toolbox.close()
        self.browser.close_target(tab)
