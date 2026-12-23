"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_browserAction_activeTab.js.

The add-ons' code is Firefox's, as it is. https://example.com/ is a local
HTTPS server here. clickBrowserAction() with {button: 1} is a real middle
click on the add-on's toolbar button. Firefox's
ext.tabManager.hasActiveTabPermission(tab), a Gecko internal, is read from
what the grant gives (browser_ext_pageAction_activeTab.has_active_tab_permission()).
Firefox's mousedown before the middle click is the left mouse button held on
the button, until after the click.

Left out: `pendingPopup` and `activeTabForPreload`, Gecko internals of the
popup that Firefox loads before the click ends.
"""

from extension_test_utils import JS
from firefox import head
from firefox.browser_ext_pageAction_activeTab import has_active_tab_permission


class BrowserActionActiveTabTest(head.HttpsTest):

    def middle_click_browser_action(self):
        """clickBrowserAction(extension, window, {button: 1})."""
        head.synthesize_mouse_at_center(self, head.action_button(self), button=1)

    def test_01_middle_click_with_activeTab(self):
        tab = self.open_tab('https://example.com/')
        self.addCleanup(self.browser.close_target, tab)

        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_area': 'navbar',
                },
                'permissions': ['activeTab'],
            },

            background=JS('''function background() {
      browser.browserAction.onClicked.addListener(async (tab, info) => {
        browser.test.assertEq(1, info.button, "Expected button value");
        browser.test.assertEq(
          "https://example.com/",
          tab.url,
          "tab.url has the expected url"
        );
        await browser.tabs.insertCSS(tab.id, {
          code: "body { border: 20px solid red; }",
        });
        browser.test.sendMessage("onClick");
      });
      browser.test.sendMessage("ready");
    }'''))

        extension.startup()
        extension.await_message('ready')

        self.is_(has_active_tab_permission(self, extension), False,
                 'Active tab was not granted permission')

        self.middle_click_browser_action()
        extension.await_message('onClick')

        self.is_(has_active_tab_permission(self, extension), True,
                 'Active tab was granted permission')
        extension.unload()

    def test_02_middle_click_with_activeTab_and_popup(self):
        tab = self.open_tab('https://example.com/')
        self.addCleanup(self.browser.close_target, tab)

        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_popup': 'popup.html',
                    'browser_style': True,
                    'default_area': 'navbar',
                },
                'permissions': ['activeTab'],
            },

            files={
                'popup.html': '<!DOCTYPE html><html><head><meta charset="utf-8"></head></html>',
            },

            background=JS('''function background() {
      browser.browserAction.onClicked.addListener(async (tab, info) => {
        browser.test.assertEq(1, info.button, "Expected button value");
        browser.test.assertEq(
          "https://example.com/",
          tab.url,
          "tab.url has the expected url"
        );
        await browser.tabs.insertCSS(tab.id, {
          code: "body { border: 20px solid red; }",
        });
        browser.test.sendMessage("onClick");
      });
      browser.test.sendMessage("ready");
    }'''))

        extension.startup()
        extension.await_message('ready')

        x, y = head.action_button(self).center
        self.browser.xdotool('mousemove', str(x), str(y), 'mousedown', '1')
        self.addCleanup(self.browser.xdotool, 'mouseup', '1')

        self.middle_click_browser_action()
        extension.await_message('onClick')

        self.is_(has_active_tab_permission(self, extension), True,
                 'Active tab was granted permission')

        self.browser.xdotool('mouseup', '1')

        extension.unload()

    def test_03_middle_click_without_activeTab(self):
        tab = self.open_tab('https://example.com/')
        self.addCleanup(self.browser.close_target, tab)

        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_area': 'navbar',
                },
            },

            background=JS('''function background() {
      browser.browserAction.onClicked.addListener(async (tab, info) => {
        browser.test.assertEq(1, info.button, "Expected button value");
        browser.test.assertEq(tab.url, undefined, "tab.url is undefined");
        await browser.test.assertRejects(
          browser.tabs.insertCSS(tab.id, {
            code: "body { border: 20px solid red; }",
          }),
          "Missing host permission for the tab",
          "expected failure of tabs.insertCSS without permission"
        );
        browser.test.sendMessage("onClick");
      });
      browser.test.sendMessage("ready");
    }'''))

        extension.startup()
        extension.await_message('ready')

        self.middle_click_browser_action()
        extension.await_message('onClick')

        extension.unload()
