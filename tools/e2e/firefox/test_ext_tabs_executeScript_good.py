"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_tabs_executeScript_good.html.

The add-ons' code is Firefox's, as it is. AppTestDelegate's clicks are real
clicks on the toolbar button and on the page action's button in the location
bar."""

from firefox import head, head_browserAction, head_pageAction, head_tab_pages
from firefox.head_mochitest import MochitestTest


class MochitestTabsExecuteScriptGoodTest(MochitestTest):

    def test_01_testGoodPermissions(self):
        tab = self.open_tab('http://mochi.test:8888/')

        def click_page_action(extension):
            head.click_page_action(self, extension)

        def open_browser_action_popup(extension):
            self.click_browser_action(extension, tab)
            head_pageAction.await_extension_panel(self, extension)

        def open_page_action_popup(extension):
            head.click_page_action(self, extension)
            head_pageAction.await_extension_panel(self, extension)

        def close_popup(extension):
            head_browserAction.close_browser_action(self, extension)

        # Test explicit host permission
        head_tab_pages.check_has_permission(self, {'permissions': ['http://mochi.test/']})

        # Test explicit host subdomain permission
        head_tab_pages.check_has_permission(self, {'permissions': ['http://*.mochi.test/']})

        # Test explicit <all_urls> permission
        head_tab_pages.check_has_permission(self, {'permissions': ['<all_urls>']})

        # Test activeTab permission with a browser action click
        head_tab_pages.check_has_permission(
            self,
            {'permissions': ['activeTab'], 'browser_action': {}},
            content_setup='''function() {
      browser.browserAction.onClicked.addListener(() => {
        browser.test.log("Clicked.");
      });
      return Promise.resolve();
    }''',
            setup=lambda extension: self.click_browser_action(extension, tab))

        # Test activeTab permission with a page action click
        head_tab_pages.check_has_permission(
            self,
            {'permissions': ['activeTab'], 'page_action': {}},
            content_setup='''async () => {
      let [tab] = await browser.tabs.query({
        active: true,
        currentWindow: true,
      });
      await browser.pageAction.show(tab.id);
    }''',
            setup=click_page_action)

        # Test activeTab permission with a browser action w/popup click
        head_tab_pages.check_has_permission(
            self,
            {
                'permissions': ['activeTab'],
                'browser_action': {'default_popup': 'panel.html'},
            },
            setup=open_browser_action_popup,
            tear_down=close_popup)

        # Test activeTab permission with a page action w/popup click
        head_tab_pages.check_has_permission(
            self,
            {
                'permissions': ['activeTab'],
                'page_action': {'default_popup': 'panel.html'},
            },
            content_setup='''async () => {
      let [tab] = await browser.tabs.query({
        active: true,
        currentWindow: true,
      });
      await browser.pageAction.show(tab.id);
    }''',
            setup=open_page_action_popup,
            tear_down=close_popup)

        self.browser.close_target(tab)
