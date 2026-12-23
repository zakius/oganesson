"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_devtools_inspectedWindow_eval_file.js.

Firefox's permission internal:fileSchemeAllowed is "Allow access to file URLs"
on the add-on's page in chrome://extensions. An unpacked add-on starts with it
here, so the test turns it off where Firefox's hasn't got it.

Without it, Chromium doesn't load the add-on's devtools page for a file at
all, where Firefox loads it and refuses its eval(): the second task fails."""

import json

from extension_test_utils import JS, FirefoxTest
from firefox import head_devtools
from harness import wait_for

EXTENSION_ID = '@test-devtools-eval-in-file-url'


class DevToolsInspectedWindowEvalFileTest(FirefoxTest):

    def set_file_access(self, extension, allowed):
        """The switch "Allow access to file URLs", which reloads the add-on."""
        page = self.open_tab('chrome://extensions')
        target = json.dumps(extension.id)
        try:
            wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
            page.eval('chrome.developerPrivate.updateExtensionConfiguration('
                      f'{{extensionId: {target}, fileAccess: {json.dumps(allowed)}}})')
            wait_for(lambda: page.eval(
                f'chrome.developerPrivate.getExtensionInfo({target}).then(info => '
                f"info.state == 'ENABLED' && info.fileAccess.isActive == {json.dumps(allowed)})"),
                what='the add-on to load again')
        finally:
            self.browser.close_target(page)

    def run_eval_in_file_url(self, expect_allowed):
        """do_test_devtools_inspectedWindow_eval_in_file_url()."""
        dummy = self.browser.root / 'file_dummy.html'
        dummy.write_text('<html><body><p>Dummy test page</p></body></html>')
        tab = self.open_tab(dummy.as_uri())

        extension = self.load_extension(
            manifest={
                'name': 'expect_eval_allowed' if expect_allowed else 'expect_eval_denied',
                'browser_specific_settings': {'gecko': {'id': EXTENSION_ID}},
                'devtools_page': 'devtools_page.html',
            },
            files={
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_page.js': JS('''async function devtools_page() {
                  try {
                    const [evalResult, errorResult] =
                      await browser.devtools.inspectedWindow.eval("location.protocol");
                    if (browser.runtime.getManifest().name === "expect_eval_allowed") {
                      browser.test.assertEq(undefined, errorResult, "eval should not fail");
                      browser.test.assertEq("file:", evalResult, "eval should succeed");
                    } else {
                      browser.test.assertDeepEq(
                        {
                          isError: true,
                          code: "E_PROTOCOLERROR",
                          description: "Inspector protocol error: %s",
                          details: [
                            "This extension is not allowed on the current inspected window origin",
                          ],
                        },
                        errorResult,
                        "Expected error on eval failure"
                      );
                      browser.test.assertEq(undefined, evalResult, "eval should fail");
                    }
                    browser.test.notifyPass("inspectedWindow-eval-file");
                  } catch (err) {
                    browser.test.fail(`Error: ${err} :: ${err.stack}`);
                    browser.test.notifyFail("inspectedWindow-eval-file");
                  }
                }'''),
            })
        extension.startup()
        self.set_file_access(extension, expect_allowed)

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_finish('inspectedWindow-eval-file')

        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)

    def test_01_devtools_inspectedWindow_eval_in_file_url_allowed(self):
        self.run_eval_in_file_url(expect_allowed=True)

    def test_02_devtools_inspectedWindow_eval_in_file_url_disallowed(self):
        self.run_eval_in_file_url(expect_allowed=False)
