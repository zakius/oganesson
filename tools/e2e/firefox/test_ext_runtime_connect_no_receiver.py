"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_runtime_connect_no_receiver.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''function background() {
  let port = browser.runtime.connect();
  port.onDisconnect.addListener(() => {
    browser.test.assertEq(
      "Could not establish connection. Receiving end does not exist.",
      port.error && port.error.message
    );
    browser.test.notifyPass("port.onDisconnect was called");
  });
}''')


class RuntimeConnectNoReceiverTest(FirefoxTest):

    def test_01_connect_without_listener(self):
        extension = self.load_extension(background=BACKGROUND)
        extension.startup()

        extension.await_finish('port.onDisconnect was called')

        extension.unload()
