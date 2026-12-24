"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_omnibox_activeTab.js.

The add-ons' code is Firefox's, as it is. https://example.com/ is a local
server. Each add-on starts before the tab opens, since the browser restarts for
an add-on that the tests load as a permanent one.

Left out: hasActiveTabPermission() of the test's own, a Gecko internal. The
add-on's insertCSS() shows whether it has the permission.
"""

from extension_test_utils import JS
from firefox import head
from firefox.head_omnibox import KEYWORD, enter_keyword


class OmniboxActiveTabTest(head.HttpsTest):

    def enter_input(self, permissions, background):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'user-interaction@omnibox'}},
                'omnibox': {
                    'keyword': KEYWORD,
                },
                **permissions,
            },
            background=JS(background))
        extension.startup()
        extension.await_message('ready')
        tab = self.open_tab('https://example.com/')

        enter_keyword(self)
        self.browser.xdotool('key', 'Return')
        extension.await_message('onInputEntered')

        extension.unload()
        return tab

    def test_01_omnibox_input_entered_with_active_tab(self):
        tab = self.enter_input({'permissions': ['activeTab']},
                               '''async function background() {
      browser.omnibox.onInputEntered.addListener(async () => {
        let [tab] = await browser.tabs.query({
          active: true,
          currentWindow: true,
        });
        browser.test.assertEq(
          "https://example.com/",
          tab.url,
          "tab.url has the expected url"
        );
        await browser.tabs.insertCSS(tab.id, {
          code: "body { border: 20px solid red; }",
        });
        browser.test.sendMessage("onInputEntered");
      });

      browser.test.sendMessage("ready");
    }''')
        self.browser.close_target(tab)

    def test_02_omnibox_input_entered_without_active_tab(self):
        tab = self.enter_input({},
                               '''async function background() {
      browser.omnibox.onInputEntered.addListener(async () => {
        let [tab] = await browser.tabs.query({
          active: true,
          currentWindow: true,
        });
        browser.test.assertEq(tab.url, undefined, "tab.url is undefined");
        await browser.test.assertRejects(
          browser.tabs.insertCSS(tab.id, {
            code: "body { border: 20px solid red; }",
          }),
          "Missing host permission for the tab",
          "expected failure of tabs.insertCSS without permission"
        );
        browser.test.sendMessage("onInputEntered");
      });

      browser.test.sendMessage("ready");
    }''')
        self.browser.close_target(tab)
