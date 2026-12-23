"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_devtools_panels_elements.js."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_devtools
from harness import wait_for


class DevToolsPanelsElementsTest(FirefoxTest):
    hosts = ('mochi.test',)
    routes = head_devtools.ROUTES

    def test_devtools_panels_elements_on_selection_changed(self):
        tab = self.open_tab('http://mochi.test:8888/')

        extension = self.load_extension(
            manifest={'devtools_page': 'devtools_page.html'},
            files={
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_page.js': JS('''function devtools_page() {
                  browser.devtools.panels.elements.onSelectionChanged.addListener(
                    async () => {
                      const [evalResult, exceptionInfo] =
                        await browser.devtools.inspectedWindow.eval("$0 && $0.tagName");

                      if (exceptionInfo) {
                        browser.test.fail(
                          "Unexpected exceptionInfo on inspectedWindow.eval: " +
                            JSON.stringify(exceptionInfo)
                        );
                      }

                      browser.test.sendMessage("devtools_eval_result", evalResult);
                    }
                  );

                  browser.test.onMessage.addListener(msg => {
                    switch (msg) {
                      case "inspectedWindow_reload": {
                        // Force a reload to test that the expected onSelectionChanged events are sent
                        // while the page is navigating and once it has been fully reloaded.
                        browser.devtools.inspectedWindow.eval("window.location.reload();");
                        break;
                      }

                      default: {
                        browser.test.fail(`Received unexpected test.onMesssage: ${msg}`);
                      }
                    }
                  });

                  browser.test.sendMessage("devtools_page_loaded");
                }'''),
            })
        extension.startup()

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools_page_loaded')
        toolbox.select('elements')

        # The first onSelectionChanged event, fired once the inspector is open.
        self.is_(extension.await_message('devtools_eval_result'), 'BODY',
                 'Got the expected onSelectionChanged once the inspector is selected')

        # Reload the inspected tab and wait for the inspector markup view to have been
        # fully reloaded.
        head_devtools.wait_reload(tab, lambda: extension.send_message('inspectedWindow_reload'))
        wait_for(lambda: toolbox.selected_node() == 'BODY', what='the body to be selected again')

        # Expect the eval result to be undefined on the first onSelectionChanged event
        # (fired when the page is navigating away, and so the current selection is undefined).
        self.is_(extension.await_message('devtools_eval_result'), None,
                 'Got the expected onSelectionChanged once the tab is navigating')

        # Expect the eval result to be related to the body element on the second
        # onSelectionChanged event (fired when the page have been navigated to the new page).
        self.is_(extension.await_message('devtools_eval_result'), 'BODY',
                 'Got the expected onSelectionChanged once the tab has been completely reloaded')

        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)
