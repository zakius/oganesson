"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_onCreated.js.

The add-on's code is Firefox's, as it is. BrowserCommands.openTab() is the
user's Ctrl+T."""

from extension_test_utils import JS
from firefox.head_tabs import TabsTest


class TabsOnCreatedTest(TabsTest):

    def test_01_test_onCreated_active(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
            },
            background=JS('''async function background() {
      browser.tabs.onCreated.addListener(tab => {
        browser.tabs.remove(tab.id);
        browser.test.sendMessage("onCreated", tab);
      });
      browser.tabs.onUpdated.addListener((tabId, changes) => {
        browser.test.assertEq(
          '["status"]',
          JSON.stringify(Object.keys(changes)),
          "Should get no update other than 'status' during tab creation."
        );
      });
      browser.test.sendMessage("ready");
    }'''))

        extension.startup()
        extension.await_message('ready')
        self.browser.key('ctrl+t')

        tab = extension.await_message('onCreated')
        self.is_(tab['active'], True, 'Tab should be active')

        extension.unload()
