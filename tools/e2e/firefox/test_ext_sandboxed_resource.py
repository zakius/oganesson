"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_sandboxed_resource.js.

The add-on's code is Firefox's, as it is. The port leaves out
test_webext_background_sandbox_privileges: the harness puts its `browser` with
the test API in each of the add-on's pages, also the sandboxed one that must
have none."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND_SUBFRAME_SCRIPT = JS(r'''function backgroundSubframeScript() {
  document.title = "script_ran";
  import("./module1.js");
}''')

BACKGROUND_SCRIPT = JS(r'''function backgroundScript() {
  window.onload = () => {
    browser.test.assertEq(
      "script_ran",
      frames[0].document.title,
      "Sandbox with allow-scripts executes"
    );

    browser.test.assertEq(
      "Initial title",
      frames[1].document.title,
      "Sandbox without allow-scripts does not run"
    );
    browser.test.sendMessage("background_done");
  };
}''')


class SandboxedResourceTest(FirefoxTest):
    def test_02_webext_background_sandbox_iframe_import(self):
        extension = self.load_extension(
            manifest={
                'background': {
                    'page': 'background.html',
                },
            },
            files={
                'background.html': '''<!DOCTYPE>
        <html>
          <head>
            <meta charset="utf-8">
          </head>
          <body>
            <script src="background.js"></script>
            <iframe src="background-subframe.html" sandbox="allow-same-origin allow-scripts"></iframe>
            <iframe src="background-subframe.html" sandbox="allow-same-origin"></iframe>
          </body>
        </html>''',
                'background-subframe.html': '''<!DOCTYPE>
        <html>
          <title>Initial title</title>
          <head>
            <meta charset="utf-8">
            <script src="background-subframe.js"></script>
          </head>
        </html>''',
                'background-subframe.js': BACKGROUND_SUBFRAME_SCRIPT,
                'background.js': BACKGROUND_SCRIPT,
                'module1.js': 'browser.test.sendMessage("module_done")',
            })
        extension.startup()

        extension.await_message('background_done')
        extension.await_message('module_done')

        extension.unload()
