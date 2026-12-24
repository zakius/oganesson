"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_port_disconnect_on_crash.js.

The add-ons' code is Firefox's, as it is. BrowserTestUtils.crashFrame() is a
navigation to chrome://crash, which crashes the page's own process."""

from extension_test_utils import JS, FirefoxTest

TAB_TO_BG_BACKGROUND = JS(r'''function background() {
  browser.runtime.onConnect.addListener(port => {
    browser.test.assertEq("tab_to_bg", port.name, "expected port");
    browser.test.assertEq(port.sender.frameId, 0, "correct frameId");

    port.onDisconnect.addListener(() => {
      browser.test.assertEq(
        null,
        port.error,
        "port should be disconnected without errors"
      );
      browser.test.sendMessage("port_disconnected");
    });
    browser.test.sendMessage("bg_runtime_onConnect");
  });
}''')

TAB_TO_BG_CONTENT_SCRIPT = JS(r'''function () {
  let port = browser.runtime.connect({ name: "tab_to_bg" });
  port.onDisconnect.addListener(() => {
    browser.test.fail("Unexpected onDisconnect event in content script");
  });
}''')

BG_TO_TAB_BACKGROUND = JS(r'''function background() {
  browser.runtime.onMessage.addListener((msg, sender) => {
    browser.test.assertEq("contentscript_ready", msg, "expected message");
    let port = browser.tabs.connect(sender.tab.id, { name: "bg_to_tab" });
    port.onDisconnect.addListener(() => {
      browser.test.assertEq(
        null,
        port.error,
        "port should be disconnected without errors"
      );
      browser.test.sendMessage("port_disconnected");
    });
  });
}''')

BG_TO_TAB_CONTENT_SCRIPT = JS(r'''function () {
  browser.runtime.onConnect.addListener(port => {
    browser.test.assertEq("bg_to_tab", port.name, "expected port");
    port.onDisconnect.addListener(() => {
      browser.test.fail(
        "Unexpected onDisconnect event in content script"
      );
    });
    browser.test.sendMessage("tab_runtime_onConnect");
  });
  browser.runtime.sendMessage("contentscript_ready");
}''')


class PortDisconnectOnCrashTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>example</title>')}

    def connect_and_crash_tab(self, background, content_script, connected):
        extension = self.load_extension(
            manifest={
                'content_scripts': [{
                    'js': ['contentscript.js'],
                    'matches': ['http://example.com/?crashme'],
                }],
            },
            background=background,
            files={
                'contentscript.js': content_script,
            })

        extension.startup()

        tab = self.open_tab('http://example.com/?crashme')
        extension.await_message(connected)
        # The process ends without giving the content a chance to disconnect.
        tab.call('Page.navigate', url='chrome://crash')
        extension.await_message('port_disconnected')
        # The renderer logs its crash, which the test expects.
        self.browser.new_fatal_lines()
        self.browser.close_target(tab)
        extension.unload()

    def test_01_connect_from_tab_to_bg_and_crash_tab(self):
        self.connect_and_crash_tab(TAB_TO_BG_BACKGROUND, TAB_TO_BG_CONTENT_SCRIPT,
                                   'bg_runtime_onConnect')

    def test_02_connect_from_bg_to_tab_and_crash_tab(self):
        self.connect_and_crash_tab(BG_TO_TAB_BACKGROUND, BG_TO_TAB_CONTENT_SCRIPT,
                                   'tab_runtime_onConnect')
