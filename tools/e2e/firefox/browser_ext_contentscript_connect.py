"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_contentscript_connect.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import html


class ContentScriptConnectTest(FirefoxTest):
    hosts = ('mochi.test',)
    routes = {'/': html('<!DOCTYPE html><title>mochitest</title>')}

    def test_connect(self):
        tab = self.open_tab('http://mochi.test:8888/')
        extension = self.load_extension(
            manifest={'permissions': ['http://mochi.test/']},
            background=JS('''function () {
      let ports_received = 0;
      let port_messages_received = 0;

      browser.runtime.onConnect.addListener(port => {
        browser.test.assertTrue(!!port, "port1 received");

        ports_received++;
        browser.test.assertEq(1, ports_received, "1 port received");

        port.onMessage.addListener((msg, msgPort) => {
          browser.test.assertEq(
            "port message",
            msg,
            "listener1 port message received"
          );
          browser.test.assertEq(
            port,
            msgPort,
            "onMessage should receive port as second argument"
          );

          port_messages_received++;
          browser.test.assertEq(
            1,
            port_messages_received,
            "1 port message received"
          );
        });
      });
      browser.runtime.onConnect.addListener(port => {
        browser.test.assertTrue(!!port, "port2 received");

        ports_received++;
        browser.test.assertEq(2, ports_received, "2 ports received");

        port.onMessage.addListener((msg, msgPort) => {
          browser.test.assertEq(
            "port message",
            msg,
            "listener2 port message received"
          );
          browser.test.assertEq(
            port,
            msgPort,
            "onMessage should receive port as second argument"
          );

          port_messages_received++;
          browser.test.assertEq(
            2,
            port_messages_received,
            "2 port messages received"
          );

          browser.test.notifyPass("contentscript_connect.pass");
        });
      });

      browser.tabs.executeScript({ file: "script.js" }).catch(e => {
        browser.test.fail(`Error: ${e} :: ${e.stack}`);
        browser.test.notifyFail("contentscript_connect.pass");
      });
    }'''),
            files={'script.js': JS('''function () {
        let port = browser.runtime.connect();
        port.postMessage("port message");
      }''')})
        extension.startup()
        extension.await_finish('contentscript_connect.pass')
        extension.unload()
        self.browser.close_target(tab)
