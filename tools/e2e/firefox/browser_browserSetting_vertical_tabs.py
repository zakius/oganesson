"""Port of Firefox's
browser/components/extensions/test/browser/browser_browserSetting_vertical_tabs.js.

The add-on's code is Firefox's, as it is. Firefox's pref sidebar.verticalTabs
is Helium's layout here (helium.browser.layout, 2 for vertical tabs), which the
test sets as the user does in Settings. Left out: the checks with
CustomizableUI and sidebar.revamp, Gecko's own."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_containers import set_pref

CLASSIC = 0
VERTICAL = 2


class VerticalTabsSettingTest(FirefoxTest):

    def is_sidebar_vertical_tabs(self):
        return self.browser.profile_prefs()['helium']['browser']['layout']['value'] == VERTICAL

    def test_01_browserSetting_vertical_tabs(self):
        ext = self.load_extension(
            manifest={
                'chrome_settings_overrides': {},
                'permissions': ['browserSettings'],
            },
            use_addon_manager='temporary',
            background=JS('''function background() {
    browser.test.onMessage.addListener(async (msg, value) => {
      switch (msg) {
        case "tryGet": {
          let getResult = await browser.browserSettings.verticalTabs.get({});
          browser.test.sendMessage("verticalTabsGet", getResult);
          break;
        }
        case "trySet": {
          await browser.browserSettings.verticalTabs.set({
            value,
          });
          browser.test.sendMessage("verticalTabsSet");
          break;
        }
        case "tryBadSet": {
          await browser.test.assertRejects(
            browser.browserSettings.verticalTabs.set({ value: 0 }),
            /0 is not a valid value for verticalTabs/,
            "verticalTabs.set rejects with an invalid value."
          );

          await browser.test.assertRejects(
            browser.browserSettings.verticalTabs.set({ value: "bad" }),
            /bad is not a valid value for verticalTabs/,
            "verticalTabs.set rejects with an invalid value."
          );
          browser.test.sendMessage("verticalTabsBadSet");
          break;
        }
        case "tryClear": {
          await browser.browserSettings.verticalTabs.clear({});
          browser.test.sendMessage("verticalTabsClear");
          break;
        }
      }
    });
  }'''))
        ext.startup()

        def check(expected_value):
            ext.send_message('tryGet')
            vertical_tabs_get = ext.await_message('verticalTabsGet')
            self.is_(vertical_tabs_get['value'], expected_value,
                     f'verticalTabs setting returns the expected value: {expected_value}.')
            self.is_(self.is_sidebar_vertical_tabs(), expected_value,
                     f'expect sidebar.verticalTabs to be {expected_value}.')

        # Changes through sidebar.verticalTabs are reflected in browserSettings.verticalTabs.
        set_pref(self, 'helium.browser.layout', CLASSIC)
        check(False)
        set_pref(self, 'helium.browser.layout', VERTICAL)
        check(True)
        set_pref(self, 'helium.browser.layout', CLASSIC)
        check(False)

        # Changes through browserSettings.verticalTabs are reflected in sidebar.verticalTabs.
        ext.send_message('trySet', True)
        ext.await_message('verticalTabsSet')
        check(True)

        ext.send_message('trySet', False)
        ext.await_message('verticalTabsSet')
        check(False)

        ext.send_message('trySet', True)
        ext.await_message('verticalTabsSet')

        ext.send_message('tryClear')
        ext.await_message('verticalTabsClear')
        check(False)

        # Non-boolean values cannot be set.
        ext.send_message('tryBadSet')
        ext.await_message('verticalTabsBadSet')

        ext.unload()
