"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_executeScript_good.js.

The add-ons' code is Firefox's, as it is. The key press and the click on the
menu's item are real ones. forceGC() is Gecko's."""

from extension_test_utils import FirefoxTest
from firefox import head, head_tab_pages


class TabsExecuteScriptGoodTest(FirefoxTest):
    hosts = head_tab_pages.HOSTS
    routes = head_tab_pages.ROUTES

    def test_01_testGoodPermissions(self):
        tab = self.open_tab('http://mochi.test:8888/')

        def press_key(extension):
            head_tab_pages.press_command_key(self, extension)

        # Test activeTab permission with a command key press
        head_tab_pages.check_has_permission(
            self,
            {
                'permissions': ['activeTab'],
                'commands': {
                    'test-tabs-executeScript': {
                        'suggested_key': {
                            'default': 'Alt+Shift+K',
                        },
                    },
                },
            },
            '''function () {
      browser.commands.onCommand.addListener(function (command) {
        if (command == "test-tabs-executeScript") {
          browser.test.sendMessage("tabs-command-key-pressed");
        }
      });
      return Promise.resolve();
    }''',
            press_key)

        # Test activeTab permission with _execute_browser_action command
        head_tab_pages.check_has_permission(
            self,
            {
                'permissions': ['activeTab'],
                'browser_action': {},
                'commands': {
                    '_execute_browser_action': {
                        'suggested_key': {
                            'default': 'Alt+Shift+K',
                        },
                    },
                },
            },
            '''function () {
      browser.browserAction.onClicked.addListener(() => {
        browser.test.sendMessage("tabs-command-key-pressed");
      });
      return Promise.resolve();
    }''',
            press_key)

        # Test activeTab permission with _execute_page_action command
        head_tab_pages.check_has_permission(
            self,
            {
                'permissions': ['activeTab'],
                'page_action': {},
                'commands': {
                    '_execute_page_action': {
                        'suggested_key': {
                            'default': 'Alt+Shift+K',
                        },
                    },
                },
            },
            '''async function () {
      browser.pageAction.onClicked.addListener(() => {
        browser.test.sendMessage("tabs-command-key-pressed");
      });
      let [tab] = await browser.tabs.query({
        active: true,
        currentWindow: true,
      });
      await browser.pageAction.show(tab.id);
    }''',
            press_key)

        def click_menu_item(extension):
            menu = head.open_context_menu(self, tab, 'a[href]')
            item = menu.by_label('activeTab')
            self.assertTrue(item, "the menu has the add-on's item")
            head.close_extension_context_menu(self, item[0])

        # Test activeTab permission with a context menu click
        head_tab_pages.check_has_permission(
            self,
            {'permissions': ['activeTab', 'contextMenus']},
            '''function () {
      return new Promise(resolve => {
        browser.contextMenus.create(
          { title: "activeTab", contexts: ["all"] },
          resolve
        );
      });
    }''',
            click_menu_item)

        self.browser.close_target(tab)
