"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_runtime_disconnect.html.

The add-on's code is Firefox's, as it is. The windows that Firefox's test opens
are tabs here, and mochitest's servers are `hosts`, which speak plain HTTP: the
page goes to http://example.com/, where Firefox's goes to https://example.com."""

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
    port.onDisconnect.addListener(() => {
      browser.test.assertEq(null, port.error, "The port is implicitly closed without errors when the other context unloads");
      // Closing an already-disconnected port is a no-op.
      port.disconnect();
      port.disconnect();
      browser.test.sendMessage("disconnected");
    });
    browser.test.sendMessage("connected");
  });
}''')

CONTENT_SCRIPT = JS(r'''function contentScript() {
  browser.runtime.connect({name: "ernie"});
}''')


class RuntimeDisconnectTest(FirefoxTest):
    hosts = ('mochi.test', 'example.com')
    routes = {
        PATH: (200, {'Content-Type': 'text/html'}, FILE_SAMPLE),
        '/': (200, {'Content-Type': 'text/html'}, b''),
    }

    def test_01_contentscript(self):
        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'permissions': ['tabs'],
                'content_scripts': [{
                    'matches': ['http://mochi.test/*/file_sample.html'],
                    'js': ['content_script.js'],
                    'run_at': 'document_idle',
                }],
            },
            files={
                'content_script.js': CONTENT_SCRIPT,
            })
        extension.startup()

        win = self.open_tab(f'http://mochi.test:8888{PATH}')
        extension.await_message('connected')
        self.browser.close_target(win)
        extension.await_message('disconnected')

        win = self.open_tab(f'http://mochi.test:8888{PATH}')
        extension.await_message('connected')

        # Add an "unload" listener so that we don't put the window in the
        # bfcache. This way it gets destroyed immediately upon navigation.
        win.eval('addEventListener("unload", function() {})')

        self.load_url(win, 'http://example.com/')
        extension.await_message('disconnected')
        self.browser.close_target(win)

        extension.unload()
