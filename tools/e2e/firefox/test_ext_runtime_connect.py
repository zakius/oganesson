"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_runtime_connect.html.

The add-on's code is Firefox's, as it is. The window that Firefox's test opens
is a tab here, and mochitest's server is `hosts`."""

from extension_test_utils import JS, FirefoxTest

PATH = '/tests/toolkit/components/extensions/test/mochitest/file_sample.html'
FILE_SAMPLE = b"""<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
<title>file sample</title>
</head>
<body>

<div id="test">Sample text</div>

</body>
</html>
"""

BACKGROUND = JS(r'''function background() {
  browser.runtime.onConnect.addListener(port => {
    browser.test.assertEq(port.name, "ernie", "port name correct");
    browser.test.assertTrue(port.sender.url.endsWith("file_sample.html"), "URL correct");
    browser.test.assertTrue(port.sender.tab.url.endsWith("file_sample.html"), "tab URL correct");
    browser.test.assertEq(port.sender.frameId, 0, "frameId of top frame");
    browser.test.assertEq(new URL(port.sender.url).origin, port.sender.origin, "sender origin correct");

    let expected = "message 1";
    port.onMessage.addListener(msg => {
      browser.test.assertEq(msg, expected, "message is expected");
      if (expected == "message 1") {
        port.postMessage("message 2");
        expected = "message 3";
      } else if (expected == "message 3") {
        expected = "disconnect";
        browser.test.notifyPass("runtime.connect");
      }
    });
    port.onDisconnect.addListener(() => {
      browser.test.assertEq(null, port.error, "No error because port is closed by disconnect() at other end");
      browser.test.assertEq(expected, "disconnect", "got disconnection at right time");
    });
  });
}''')

CONTENT_SCRIPT = JS(r'''function contentScript() {
  let port = browser.runtime.connect({name: "ernie"});
  port.postMessage("message 1");
  port.onMessage.addListener(msg => {
    if (msg == "message 2") {
      port.postMessage("message 3");
      port.disconnect();
    }
  });
}''')


class RuntimeConnectTest(FirefoxTest):
    hosts = ('mochi.test',)
    routes = {PATH: (200, {'Content-Type': 'text/html'}, FILE_SAMPLE)}

    def test_01_contentscript(self):
        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'permissions': ['tabs'],
                'content_scripts': [{
                    'matches': ['http://mochi.test/*/file_sample.html'],
                    'js': ['content_script.js'],
                    'run_at': 'document_start',
                }],
            },
            files={
                'content_script.js': CONTENT_SCRIPT,
            })
        extension.startup()

        win = self.open_tab(f'http://mochi.test:8888{PATH}')
        extension.await_finish('runtime.connect')

        self.browser.close_target(win)

        extension.unload()
