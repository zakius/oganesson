"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_devtools_panels_elements.js.

Left out: requiring an empty selection during navigation. Chromium can reset
its tree without reporting that intermediate state, and even when it does
report it, the asynchronous $0 evaluation may already see the new body.
The port checks the new body in either case."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_devtools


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
                  let reportedBody = false;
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

                      // Both the clear and select events can evaluate to the new BODY.
                      if (evalResult === "BODY") {
                        if (reportedBody) {
                          return;
                        }
                        reportedBody = true;
                      }
                      browser.test.sendMessage("devtools_eval_result", evalResult);
                    }
                  );

                  browser.test.onMessage.addListener(msg => {
                    switch (msg) {
                      case "inspectedWindow_reload": {
                        // Force a reload to test that the expected onSelectionChanged events are sent
                        // while the page is navigating and once it has been fully reloaded.
                        reportedBody = false;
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

        # A BODY selection in the frontend can still be the old document’s node.
        # Wait for the reload and use the extension’s evaluation in the new document.
        head_devtools.wait_reload(tab, lambda: extension.send_message('inspectedWindow_reload'))

        selection = extension.await_message('devtools_eval_result')
        if selection is None:  # No node selected while the old document goes away.
            selection = extension.await_message('devtools_eval_result')
        self.is_(selection, 'BODY',
                 'Got the expected onSelectionChanged once the tab has been completely reloaded')

        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)
