"""Port of Firefox's
browser/components/extensions/test/xpcshell/test_ext_url_overrides_newtab.js.

AboutNewTab.newTabURL is the page of a new tab that the user opens here. Its
default is this browser's own new tab page, chrome://newtab/ to an add-on.

Chromium loads no add-on without the page that its manifest names, so the add-ons
have theirs. Left out: Gecko's prefs browser.newtab.privateAllowed and
extensionControlled (verifyNewTabSettings()), and test_temporary_installation,
which installs an add-on for one session over an installed one: this browser has
no such install."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_page_overrides

DEFAULT_NEW_TAB_URL = 'chrome://newtab/'
NEWTAB_URI_2 = 'webext-newtab-1.html'
NEWTAB_URI_3 = 'webext-newtab-2.html'
EXT_2_ID = 'ext2@tests.mozilla.org'
EXT_3_ID = 'ext3@tests.mozilla.org'

CONTROLLED_BY_THIS = 'controlled_by_this_extension'
CONTROLLED_BY_OTHER = 'controlled_by_other_extensions'
NOT_CONTROLLABLE = 'not_controllable'

BACKGROUND = JS('''function background() {
    browser.test.onMessage.addListener(async msg => {
      switch (msg) {
        case "checkNewTabPage": {
          let newTabPage = await browser.browserSettings.newTabPageOverride.get(
            {}
          );
          browser.test.sendMessage("newTabPage", newTabPage);
          break;
        }
        case "trySet": {
          let setResult = await browser.browserSettings.newTabPageOverride.set({
            value: "foo",
          });
          browser.test.assertFalse(
            setResult,
            "Calling newTabPageOverride.set returns false."
          );
          browser.test.sendMessage("newTabPageSet");
          break;
        }
        case "tryClear": {
          let clearResult =
            await browser.browserSettings.newTabPageOverride.clear({});
          browser.test.assertFalse(
            clearResult,
            "Calling newTabPageOverride.clear returns false."
          );
          browser.test.sendMessage("newTabPageCleared");
          break;
        }
      }
    });
  }''')


class UrlOverridesNewtabTest(FirefoxTest):

    def check_new_tab_page_override(self, ext, expected_value, expected_level_of_control):
        ext.send_message('checkNewTabPage')
        new_tab_page = ext.await_message('newTabPage')
        self.check(new_tab_page['value'].endswith(expected_value),
                   'newTabPageOverride setting returns the expected value ending with: '
                   f'{expected_value}, not {new_tab_page["value"]}.')
        self.is_(new_tab_page['levelOfControl'], expected_level_of_control,
                 'newTabPageOverride setting returns the expected levelOfControl: '
                 f'{expected_level_of_control}.')

    def test_01_multiple_extensions_overriding_newtab_page(self):
        def load(overrides, gecko_id=None, incognito_override=None):
            manifest = {'chrome_url_overrides': overrides, 'permissions': ['browserSettings']}
            if gecko_id:
                manifest['browser_specific_settings'] = {'gecko': {'id': gecko_id}}
            return self.load_extension(
                manifest=manifest, background=BACKGROUND,
                files={page: '<!DOCTYPE html>' for page in overrides.values()},
                incognito_override=incognito_override)

        ext1 = load({})
        ext2 = load({'newtab': NEWTAB_URI_2}, EXT_2_ID)
        ext3 = load({'newtab': NEWTAB_URI_3}, EXT_3_ID, 'spanning')

        ext1.startup()
        self.check_new_tab_page_override(ext1, DEFAULT_NEW_TAB_URL, NOT_CONTROLLABLE)

        ext2.startup()
        self.check_new_tab_page_override(ext1, NEWTAB_URI_2, CONTROLLED_BY_OTHER)
        self.check_new_tab_page_override(ext2, NEWTAB_URI_2, CONTROLLED_BY_THIS)

        # Verify that calling set and clear do nothing.
        ext2.send_message('trySet')
        ext2.await_message('newTabPageSet')
        self.check_new_tab_page_override(ext1, NEWTAB_URI_2, CONTROLLED_BY_OTHER)

        ext2.send_message('tryClear')
        ext2.await_message('newTabPageCleared')
        self.check_new_tab_page_override(ext1, NEWTAB_URI_2, CONTROLLED_BY_OTHER)

        # Disable the second extension.
        head_page_overrides.set_enabled(self, ext2, False)
        self.check_new_tab_page_override(ext1, DEFAULT_NEW_TAB_URL, NOT_CONTROLLABLE)

        # Re-enable the second extension.
        head_page_overrides.set_enabled(self, ext2, True)
        self.check_new_tab_page_override(ext2, NEWTAB_URI_2, CONTROLLED_BY_THIS)

        ext1.unload()
        self.check_new_tab_page_override(ext2, NEWTAB_URI_2, CONTROLLED_BY_THIS)

        ext3.startup()
        self.check_new_tab_page_override(ext2, NEWTAB_URI_3, CONTROLLED_BY_OTHER)

        # Disable the second extension.
        head_page_overrides.set_enabled(self, ext2, False)
        self.check_new_tab_page_override(ext3, NEWTAB_URI_3, CONTROLLED_BY_THIS)

        # Re-enable the second extension.
        head_page_overrides.set_enabled(self, ext2, True)
        self.check_new_tab_page_override(ext3, NEWTAB_URI_3, CONTROLLED_BY_THIS)

        ext3.unload()
        self.check_new_tab_page_override(ext2, NEWTAB_URI_2, CONTROLLED_BY_THIS)

        ext2.unload()
        page = self.open_tab('chrome://newtab/')
        self.check(not head_page_overrides.location(page).startswith(('chrome-extension://', 'moz-extension://')),
                   'newTabURL url is reset to the default.')
        self.browser.close_target(page)
