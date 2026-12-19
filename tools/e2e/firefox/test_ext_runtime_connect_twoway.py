"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_runtime_connect_twoway.html.

The add-ons' code is Firefox's, as it is. The window that Firefox's test opens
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

BIDIRECTIONAL_BACKGROUND = JS(r'''function background() {
  let onConnectCount = 0;
  browser.runtime.onConnect.addListener(port => {
    // 3. onConnect by connect() from CS.
    browser.test.assertEq("from-cs", port.name);
    browser.test.assertEq(1, ++onConnectCount,
                          "BG onConnect should be called once");

    let tabId = port.sender.tab.id;
    browser.test.assertTrue(tabId, "content script must have a tab ID");

    let port2;
    let postMessageCount1 = 0;
    port.onMessage.addListener(msg => {
      // 11. port.onMessage by port.postMessage in CS.
      browser.test.assertEq("from CS to port", msg);
      browser.test.assertEq(1, ++postMessageCount1,
                            "BG port.onMessage should be called once");

      // 12. should trigger port2.onMessage in CS.
      port2.postMessage("from BG to port2");
    });

    // 4. Should trigger onConnect in CS.
    port2 = browser.tabs.connect(tabId, {name: "from-bg"});
    let postMessageCount2 = 0;
    port2.onMessage.addListener(msg => {
      // 7. onMessage by port2.postMessage in CS.
      browser.test.assertEq("from CS to port2", msg);
      browser.test.assertEq(1, ++postMessageCount2,
                            "BG port2.onMessage should be called once");

      // 8. Should trigger port.onMessage in CS.
      port.postMessage("from BG to port");
    });
  });

  // 1. Notify test runner to create a new tab.
  browser.test.sendMessage("ready");
}''')

BIDIRECTIONAL_CONTENT_SCRIPT = JS(r'''function contentScript() {
  let onConnectCount = 0;
  let port;
  browser.runtime.onConnect.addListener(port2 => {
    // 5. onConnect by connect() from BG.
    browser.test.assertEq("from-bg", port2.name);
    browser.test.assertEq(1, ++onConnectCount,
                          "CS onConnect should be called once");

    let postMessageCount2 = 0;
    port2.onMessage.addListener(msg => {
      // 12. port2.onMessage by port2.postMessage in BG.
      browser.test.assertEq("from BG to port2", msg);
      browser.test.assertEq(1, ++postMessageCount2,
                            "CS port2.onMessage should be called once");

      // TODO(robwu): Do not explicitly disconnect, it should not be a problem
      // if we keep the ports open. However, not closing the ports causes the
      // test to fail with NS_ERROR_NOT_INITIALIZED in ExtensionUtils.jsm, in
      // Port.prototype.disconnect (nsIMessageSender.sendAsyncMessage).
      port.disconnect();
      port2.disconnect();
      browser.test.notifyPass("ping pong done");
    });
    // 6. should trigger port2.onMessage in BG.
    port2.postMessage("from CS to port2");
  });

  // 2. should trigger onConnect in BG.
  port = browser.runtime.connect({name: "from-cs"});
  let postMessageCount1 = 0;
  port.onMessage.addListener(msg => {
    // 9. onMessage by port.postMessage in BG.
    browser.test.assertEq("from BG to port", msg);
    browser.test.assertEq(1, ++postMessageCount1,
                          "CS port.onMessage should be called once");

    // 10. should trigger port.onMessage in BG.
    port.postMessage("from CS to port");
  });
}''')

DISCONNECT_BACKGROUND = JS(r'''function background() {
  browser.runtime.onConnect.addListener(port => {
    browser.test.assertEq("from_cs", port.name);
    port.onDisconnect.addListener(() => {
      browser.test.assertEq(null, port.error, "Disconnect without error");

      // This should trigger onConnect + onDisconnect in contentScript.
      browser.tabs.connect(port.sender.tab.id, { name: "bye" }).disconnect();
    });
  });
  browser.test.sendMessage("ready");
}''')

DISCONNECT_CONTENT_SCRIPT = JS(r'''function contentScript() {
  browser.runtime.onConnect.addListener(port => {
    browser.test.assertEq("bye", port.name);
    port.onDisconnect.addListener(() => {
      browser.test.assertEq(null, port.error, "Disconnect without error");
      browser.test.notifyPass("ping pong done");
    });
  });
  // This should trigger onConnect + onDisconnect in background.
  browser.runtime.connect({ name: "from_cs" }).disconnect();
}''')


class RuntimeConnectTwowayTest(FirefoxTest):
    hosts = ('mochi.test',)
    routes = {PATH: (200, {'Content-Type': 'text/html'}, FILE_SAMPLE)}

    def ping_pong(self, background, content_script):
        extension = self.load_extension(
            background=background,
            manifest={
                'content_scripts': [{
                    'js': ['contentscript.js'],
                    'matches': ['*://mochi.test/*/file_sample.html'],
                }],
            },
            files={
                'contentscript.js': content_script,
            })
        extension.startup()

        extension.await_message('ready')

        win = self.open_tab(f'http://mochi.test:8888{PATH}')
        extension.await_finish('ping pong done')
        self.browser.close_target(win)

        extension.unload()

    def test_01_connect_bidirectionally_and_postMessage(self):
        self.ping_pong(BIDIRECTIONAL_BACKGROUND, BIDIRECTIONAL_CONTENT_SCRIPT)

    # Regression test for https://bugzilla.mozilla.org/show_bug.cgi?id=1931902
    def test_02_disconnect_on_connect(self):
        self.ping_pong(DISCONNECT_BACKGROUND, DISCONNECT_CONTENT_SCRIPT)
