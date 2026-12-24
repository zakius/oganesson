"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_connect_and_move_tabs.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''function background() {
  browser.runtime.onConnect.addListener(port => {
    port.onDisconnect.addListener(() => {
      browser.test.fail(
        "onDisconnect should not fire because the port is to be closed from this side"
      );
      browser.test.sendMessage("port_disconnected");
    });
    port.onMessage.addListener(async msg => {
      browser.test.assertEq("connect_from_script", msg, "expected message");
      // Move a tab to a new window and back. Regression test for bugzil.la/1448674
      let { windowId, id: tabId, index } = port.sender.tab;
      await browser.windows.create({ tabId });
      await browser.tabs.move(tabId, { index, windowId });
      await browser.windows.create({ tabId });
      await browser.tabs.move(tabId, { index, windowId });
      try {
        // When the port is unexpectedly disconnected, postMessage will throw an error.
        port.postMessage("ping");
      } catch (e) {
        browser.test.fail(`Error: ${e} :: ${e.stack}`);
        browser.test.sendMessage("port_ping_ponged_before_disconnect");
      }
    });

    browser.runtime.onMessage.addListener(async (msg, sender) => {
      if (msg == "disconnect-me") {
        port.disconnect();
        // Now port.onDisconnect should fire in the content script.
      } else if (msg == "close-tab") {
        await browser.tabs.remove(sender.tab.id);
        browser.test.sendMessage("closed_tab");
      }
    });
  });

  browser.test.onMessage.addListener(msg => {
    browser.test.assertEq("open_extension_tab", msg, "expected message");
    browser.tabs.create({ url: "tab.html" });
  });
}''')

SCRIPT = JS(r'''function () {
  let port = browser.runtime.connect();
  port.onMessage.addListener(msg => {
    browser.test.assertEq("ping", msg, "expected message");
    browser.test.sendMessage("port_ping_ponged_before_disconnect");
    port.onDisconnect.addListener(() => {
      browser.test.sendMessage("port_disconnected");
      browser.runtime.sendMessage("close-tab");
    });
    browser.runtime.sendMessage("disconnect-me");
  });
  port.postMessage("connect_from_script");
}''')

TAB_HTML = '''
        <!DOCTYPE html><meta charset="utf-8">
        <script src="script.js"></script>
      '''


# Tests that the Port object created by browser.runtime.connect is not
# prematurely disconnected as the underlying message managers change when a
# tab is moved between windows.
class ConnectAndMoveTabsTest(FirefoxTest):
    hosts = ('mochi.test',)
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>mochitest</title>')}

    def load(self):
        return self.load_extension(
            manifest={
                'content_scripts': [{
                    'js': ['script.js'],
                    'matches': ['http://mochi.test/?discoTest'],
                }],
            },
            background=BACKGROUND,
            files={
                'tab.html': TAB_HTML,
                'script.js': SCRIPT,
            })

    def test_01_contentscript_connect_and_move_tabs(self):
        extension = self.load()
        extension.startup()
        self.open_tab('http://mochi.test:8888/?discoTest')
        extension.await_message('port_ping_ponged_before_disconnect')
        extension.await_message('port_disconnected')
        extension.await_message('closed_tab')
        extension.unload()

    def test_02_extension_tab_connect_and_move_tabs(self):
        extension = self.load()
        extension.startup()
        extension.send_message('open_extension_tab')
        extension.await_message('port_ping_ponged_before_disconnect')
        extension.await_message('port_disconnected')
        extension.await_message('closed_tab')
        extension.unload()
