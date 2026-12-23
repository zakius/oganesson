"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_sandbox_var.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest

FILE_SAMPLE = b"""<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
</head>
<body>

<div id="test">Sample text</div>

</body>
</html>
"""

CONTENT_SCRIPT = JS('''function contentScript() {
  window.x = 12;
  browser.test.assertEq(window.x, 12, "x is 12");
  browser.test.notifyPass("background test passed");
}''')


class SandboxVarTest(FirefoxTest):
    routes = {'/data/file_sample.html': (200, {'Content-Type': 'text/html'}, FILE_SAMPLE)}

    def test_01_contentscript(self):
        extension = self.load_extension(
            manifest={
                'content_scripts': [
                    {
                        'matches': ['http://localhost/*/file_sample.html'],
                        'js': ['content_script.js'],
                        'run_at': 'document_idle',
                    },
                ],
            },
            files={
                'content_script.js': CONTENT_SCRIPT,
            })
        extension.startup()

        content_page = self.open_tab(self.server.url('/data/file_sample.html', host='localhost'))

        extension.await_finish()
        self.browser.close_target(content_page)

        extension.unload()
