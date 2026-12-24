"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_update.js.

The add-on's code is Firefox's, as it is. Two pages of mochi.test stand for
Firefox's about:robots and about:config."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_tab_pages
from firefox.head import BASE


class TabsUpdateTest(FirefoxTest):
    hosts = head_tab_pages.HOSTS
    routes = head_tab_pages.ROUTES

    def test_01_update_active(self):
        head_tab_pages.blank_first_tab(self)
        tab1 = self.open_tab('http://mochi.test:8888/')
        tab2 = self.open_tab(f'{BASE}file_dummy.html')

        head_tab_pages.select_tab(tab1)

        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
            },
            background=JS('''function () {
      browser.tabs.query(
        {
          lastFocusedWindow: true,
        },
        function (tabs) {
          browser.test.assertEq(tabs.length, 3, "should have three tabs");

          tabs.sort((tab1, tab2) => tab1.index - tab2.index);

          browser.test.assertEq(tabs[0].url, "about:blank", "first tab blank");
          tabs.shift();

          browser.test.assertTrue(tabs[0].active, "tab 0 active");
          browser.test.assertFalse(tabs[1].active, "tab 1 inactive");

          browser.tabs.update(tabs[1].id, { active: true }, function () {
            browser.test.sendMessage("check");
          });
        }
      );
    }'''))

        extension.startup()
        extension.await_message('check')

        self.assertEqual(tab2.eval('document.visibilityState'), 'visible', 'correct tab selected')
        self.assertEqual(tab1.eval('document.visibilityState'), 'hidden')

        extension.unload()

        self.browser.close_target(tab1)
        self.browser.close_target(tab2)
