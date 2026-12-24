"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_runtime_ports.js.

The add-on's code is Firefox's, as it is. Firefox's content pages are tabs."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''function background() {
  let num = 0;
  let ports = {};
  let done = false;

  browser.runtime.onConnect.addListener(port => {
    num++;
    ports[num] = port;

    port.onMessage.addListener(msg => {
      browser.test.assertEq(msg, "port-2-response", "Got port 2 response");
      browser.test.sendMessage(msg + "-received");
      done = true;
    });

    port.onDisconnect.addListener(() => {
      if (port === ports[1]) {
        browser.test.log("Port 1 disconnected, sending message via port 2");
        ports[2].postMessage("port-2-msg");
      } else {
        browser.test.assertTrue(
          done,
          "Port 2 disconnected only after a full roundtrip received"
        );
      }
    });

    browser.test.sendMessage("port-connect-" + num);
  });
}''')

SCRIPT = JS(r'''function () {
  let port = browser.runtime.connect();
  port.onMessage.addListener(msg => {
    browser.test.assertEq(msg, "port-2-msg", "Got message via port 2");
    port.postMessage("port-2-response");
  });
}''')


class RuntimePortsTest(FirefoxTest):

    def test_01_port_disconnected_from_wrong_window(self):
        extension = self.load_extension(
            background=BACKGROUND,
            files={
                'page.html': '''
        <!DOCTYPE html><meta charset="utf8">
        <script src="script.js"></script>
      ''',
                'script.js': SCRIPT,
            })
        extension.startup()
        url = f'chrome-extension://{extension.id}/page.html'

        # First page opens port 1.
        page1 = self.open_tab(url)
        extension.await_message('port-connect-1')

        # Second page opens port 2.
        page2 = self.open_tab(url)
        extension.await_message('port-connect-2')

        # Closing the first page should not close port 2.
        self.browser.close_target(page1)
        # Roundtrip message through port 2 received.
        extension.await_message('port-2-response-received')

        self.browser.close_target(page2)
        extension.unload()
