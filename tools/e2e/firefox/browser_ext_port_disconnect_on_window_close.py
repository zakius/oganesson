"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_port_disconnect_on_window_close.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''function background() {
  browser.runtime.onConnect.addListener(port => {
    browser.test.assertEq("page_to_bg", port.name, "expected port");
    port.onDisconnect.addListener(() => {
      browser.test.assertEq(
        null,
        port.error,
        "port should be disconnected without errors"
      );
      browser.test.sendMessage("port_disconnected");
    });
    browser.windows.remove(port.sender.tab.windowId);
  });

  browser.windows.create({ url: "page.html" });
}''')

PAGE = JS(r'''function () {
  let port = browser.runtime.connect({ name: "page_to_bg" });
  port.onDisconnect.addListener(() => {
    browser.test.fail("Unexpected onDisconnect event in page");
  });
}''')


class PortDisconnectOnWindowCloseTest(FirefoxTest):

    # Regression test for https://bugzil.la/1392067 .
    def test_01_connect_from_window_and_close(self):
        extension = self.load_extension(
            background=BACKGROUND,
            files={
                'page.html': '<!DOCTYPE html><meta charset="utf-8"><script src="page.js"></script>',
                'page.js': PAGE,
            })

        extension.startup()
        extension.await_message('port_disconnected')
        extension.unload()
