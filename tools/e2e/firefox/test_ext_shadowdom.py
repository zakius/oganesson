"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_shadowdom.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest

FILE_SHADOWDOM_HTML = b"""<!DOCTYPE HTML>
<html>
<head>
<meta charset="utf-8">
</head>
<body>
<div id="host">host</div>
<input>
<input type="date">
<select></select>
<video controls></video>
<script>
  "use strict";
  document.getElementById("host").attachShadow({mode: "closed"});
</script>
</body>
</html>
"""

BACKGROUND_SCRIPT = JS(r'''function backgroundScript() {
  browser.test.assertTrue(
    "openOrClosedShadowRoot" in document.documentElement,
    "Should have openOrClosedShadowRoot in Element in background script."
  );
}''')

CONTENT_SCRIPT = JS(r'''function contentScript() {
  let host = document.getElementById("host");
  browser.test.assertTrue(
    "openOrClosedShadowRoot" in host,
    "Should have openOrClosedShadowRoot in Element."
  );
  let shadowRoot = host.openOrClosedShadowRoot;
  browser.test.assertEq(
    shadowRoot.mode,
    "closed",
    "Should have closed ShadowRoot."
  );
  for (let element of document.querySelectorAll("input,select,video")) {
    browser.test.assertEq(
      element.openOrClosedShadowRoot,
      null,
      "Should not expose UA shadow roots."
    );
  }
  browser.test.sendMessage("contentScript");
}''')


class ShadowdomTest(FirefoxTest):
    routes = {'/data/file_shadowdom.html': (
        200, {'Content-Type': 'text/html'}, FILE_SHADOWDOM_HTML)}

    def test_01_contentscript_shadowDOM(self):
        extension = self.load_extension(
            manifest={
                'content_scripts': [
                    {
                        'matches': ['http://*/*/file_shadowdom.html'],
                        'js': ['content_script.js'],
                    },
                ],
            },
            background=BACKGROUND_SCRIPT,
            files={
                'content_script.js': CONTENT_SCRIPT,
            })
        extension.startup()

        content_page = self.open_tab(
            self.server.url('/data/file_shadowdom.html', host='localhost'))
        extension.await_message('contentScript')

        self.browser.close_target(content_page)
        extension.unload()
