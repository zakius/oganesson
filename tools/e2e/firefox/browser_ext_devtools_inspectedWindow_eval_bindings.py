"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_devtools_inspectedWindow_eval_bindings.js.

The page is Firefox's file_inspectedwindow_eval.html, as it is. inspect() of a
JavaScript object opens Firefox's split console with the object in it; in
Chromium it does nothing, so the last check fails. Left out: how many nodes
the object's preview has there, Firefox's console's own DOM."""

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_devtools
from harness import wait_for

TEST_TARGET_URL = f'{head.BASE}file_inspectedwindow_eval.html'
TEST_TARGET_HTML = b'''<!DOCTYPE html>
<html>
  <head>
    <meta charset="utf-8">
    <script>
      "use strict";

      // eslint-disable-next-line no-unused-vars
      function test_inspect_function() {
        // a function to inspect using `inspect(test_inspect_function)`,
        // the related test case asserts that it is defined at line 9
        // of this file.
      }

      function test_bound_target() {
        // Another function to inspect, expected to be located at line 15.
      }

      window.test_bound_function = test_bound_target.bind(window);
    </script>
  </head>
  <body>
    <div id="container">
      <span id="nested-container">
        <a id="link-to-inspect" href="#link-ref">link to inspect</a>
      </span>
    </div>
  </body>
</html>
'''


class DevToolsInspectedWindowEvalBindingsTest(FirefoxTest):
    hosts = ('mochi.test',)
    routes = {
        f'{head.DIR}file_inspectedwindow_eval.html':
            (200, head_devtools.HTML, TEST_TARGET_HTML),
    }

    def test_devtools_inspectedWindow_eval_bindings(self):
        tab = self.open_tab(TEST_TARGET_URL)

        extension = self.load_extension(
            manifest={'devtools_page': 'devtools_page.html'},
            files={
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_page.js': JS('''function devtools_page() {
                  browser.test.onMessage.addListener(async (msg, ...args) => {
                    if (msg !== "inspectedWindow-eval-request") {
                      browser.test.fail(`Unexpected test message received: ${msg}`);
                      return;
                    }

                    try {
                      const [evalResult, errorResult] =
                        await browser.devtools.inspectedWindow.eval(...args);
                      browser.test.sendMessage("inspectedWindow-eval-result", {
                        evalResult,
                        errorResult,
                      });
                    } catch (err) {
                      browser.test.sendMessage("inspectedWindow-eval-result");
                      browser.test.fail(`Error: ${err} :: ${err.stack}`);
                    }
                  });
                  browser.test.sendMessage("devtools-page-loaded");
                }'''),
            })
        extension.startup()

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools-page-loaded')

        def evaluate(expression):
            extension.send_message('inspectedWindow-eval-request', expression)
            return extension.await_message('inspectedWindow-eval-result')

        # Test $0 binding with no selected node.
        self.is_(evaluate('$0'), {}, 'Got the expected eval result')

        # Test $0 binding with a selected node in the inspector.
        toolbox.select('elements')
        wait_for(toolbox.selected_node, what='the selected node')
        self.is_(evaluate('$0 && $0.tagName'), {'evalResult': 'BODY'},
                 'Got the expected eval result')

        # Test that inspect($0) switch the developer toolbox to the inspector.
        toolbox.select(head_devtools.BLANK_PANEL)
        evaluate("inspect(document.querySelector('a#link-to-inspect'))")
        toolbox.wait_selected('elements')
        wait_for(lambda: toolbox.selected_node() == 'A',
                 what='the expected DOM node to be selected in the inspector')

        def wait_source_selected(filename, line):
            """expectedSourceSelected()."""
            def location():
                return toolbox.eval('''(() => {
                    const frame = Sources.SourcesPanel.SourcesPanel.instance().sourcesView()
                        .currentSourceFrame();
                    const state = frame?.textEditor.state;
                    return state && [frame.uiSourceCode().url(),
                                     state.doc.lineAt(state.selection.main.head).number];
                })()''')

            def selected():
                found = location()
                return found and filename in found[0] and found[1] == line
            wait_for(selected, what='the expected function to be selected in the jsdebugger panel')

        # Test inspectedWindow.eval inspect() binding called for a function.
        evaluate('inspect(test_inspect_function)')
        toolbox.wait_selected('sources')
        wait_source_selected('file_inspectedwindow_eval.html', 9)

        # Test inspectedWindow.eval inspect() bound function.
        evaluate('inspect(test_bound_function)')
        wait_source_selected('file_inspectedwindow_eval.html', 15)

        # Test inspectedWindow.eval inspect() binding called for a JS object.
        evaluate("inspect({testkey: 'testvalue'})")
        wait_for(lambda: toolbox.eval('UI.InspectorView.InspectorView.instance().drawerVisible()'),
                 what='the split console to open with the object')

        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)
