"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_hide_update.js.

The add-ons' code is Firefox's, as it is. Where Firefox's test reads the tab's
`hidden` from gBrowser, the port counts the tabs that the tab strip shows
(head.wait_visible_tabs()). An update is the new version loaded over the
running one, and the add-on manager's disable() is head.set_enabled(). There
is no notice to dismiss after the first hidden tab (dubna#44)."""

from extension_test_utils import JS, FirefoxTest
from firefox import head

ID = '@test-tabs-addon'


class TabsHideUpdateTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>index</title>')}

    def get_extension(self):
        return self.load_extension(
            manifest={
                'version': '1.0',
                'browser_specific_settings': {'gecko': {'id': ID}},
                'permissions': ['tabs', 'tabHide'],
            },
            use_addon_manager='temporary',
            background=JS('''async function background() {
    let tabs = await browser.tabs.query({ url: "http://example.com/" });
    let testTab = tabs[0];

    browser.tabs.onUpdated.addListener((tabId, changeInfo) => {
      if ("hidden" in changeInfo) {
        browser.test.assertEq(tabId, testTab.id, "correct tab was hidden");
        browser.test.assertTrue(changeInfo.hidden, "tab is hidden");
        browser.test.sendMessage("changeInfo");
      }
    });

    let hidden = await browser.tabs.hide(testTab.id);
    browser.test.assertEq(hidden[0], testTab.id, "tabs.hide hide the tab");
    tabs = await browser.tabs.query({ hidden: true });
    browser.test.assertEq(
      tabs[0].id,
      testTab.id,
      "tabs.query result was hidden"
    );
    browser.test.sendMessage("ready");
  }'''))

    def update_extension(self, version, permissions):
        extension = self.load_extension(
            manifest={
                'version': version,
                'browser_specific_settings': {'gecko': {'id': ID}},
                'permissions': permissions,
            },
            use_addon_manager='temporary')
        extension.startup()
        return extension

    def open_background_tab(self):
        """openNewForegroundTab(), then switchTab() to the first tab, here a
        new one."""
        tab = self.open_tab('http://example.com/')
        return tab, self.open_tab('about:blank')

    def start_and_hide(self):
        extension = self.get_extension()
        extension.startup()
        # test onUpdated
        extension.await_message('ready')
        extension.await_message('changeInfo')
        # The tab is hidden by the extension.
        head.wait_visible_tabs(self, 2)
        return extension

    def test_01_tabs_update(self):
        tabs = self.open_background_tab()
        extension = self.start_and_hide()

        # Test that update doesn't show the tab when the tabHide permission
        # is present.
        second = self.update_extension('2.0', ['tabs', 'tabHide'])
        head.wait_visible_tabs(self, 2)

        # Test that update does show the tab when the tabHide permission is
        # removed.
        third = self.update_extension('3.0', ['tabs'])
        head.wait_visible_tabs(self, 3)

        for wrapper in (extension, second, third):
            wrapper.unload()
        for tab in tabs:
            self.browser.close_target(tab)

    def test_02_tabs_disable(self):
        tabs = self.open_background_tab()
        extension = self.start_and_hide()

        # Test that disable does show the tab.
        head.set_enabled(self, extension, False)
        head.wait_visible_tabs(self, 3)

        extension.unload()
        for tab in tabs:
            self.browser.close_target(tab)
