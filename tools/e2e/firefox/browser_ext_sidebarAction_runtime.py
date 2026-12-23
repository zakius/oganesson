"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sidebarAction_runtime.js.

Firefox's sidebars open as their add-ons install; here head.show_sidebar()
opens each. The sidebar's `currentURI` is the address of the side panel's page.
The switch to the browser's own sidebar is a click on the side panel's close
button (head.hide_sidebar()), which takes the page away as the switch does.
The add-ons' code is Firefox's, as it is.
"""

from firefox import head
from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS('''function background() {
  browser.runtime.onConnect.addListener(port => {
    browser.test.assertEq(port.name, "ernie", "port name correct");
    port.onDisconnect.addListener(() => {
      browser.test.assertEq(
        null,
        port.error,
        "The port is implicitly closed without errors when the other context unloads"
      );
      port.disconnect();
      browser.test.sendMessage("disconnected");
    });
    browser.test.sendMessage("connected");
  });
}''')

FILES = {
    'sidebar.html': '''
      <!DOCTYPE html>
      <html>
      <head><meta charset="utf-8"/>
      <script src="sidebar.js"></script>
      </head>
      <body>
      A Test Sidebar
      </body></html>
    ''',
    'sidebar.js': JS('''function () {
      window.onload = () => {
        browser.runtime.connect({ name: "ernie" });
      };
    }'''),
}


class SidebarActionRuntimeTest(FirefoxTest):

    def load(self):
        return self.load_extension(
            background=BACKGROUND, files=FILES,
            manifest={'sidebar_action': {'default_panel': 'sidebar.html'}})

    def test_01_sidebar_disconnect(self):
        extension = self.load()
        extension.startup()
        head.show_sidebar(self, extension)
        extension.await_message('connected')

        self.browser.page(f'chrome-extension://{extension.id}/sidebar.html').close()

        # switching sidebar to another extension
        extension2 = self.load()
        extension2.startup()
        head.show_sidebar(self, extension2)
        extension.await_message('disconnected')
        extension2.await_message('connected')

        # switching sidebar to built-in sidebar
        head.hide_sidebar(self)
        extension2.await_message('disconnected')

        extension.unload()
        extension2.unload()
