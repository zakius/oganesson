"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_management_themes.js.

The add-on's code is Firefox's, but it finds the add-ons by their names: an `id`
in management's answers is this browser's.

Left out: Firefox's built-in themes in getAll(), and the events of its "Default"
theme, which goes off as another theme goes on and comes back after it. This
browser's own look is no add-on, so no theme is on once the test's is off."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_themes import BACKGROUND

TEST_ID = 'test_management_themes@tests.mozilla.com'


class ManagementThemesTest(FirefoxTest):
    # Its first reload would send onDisabled and onEnabled to our listener.
    wait_ubo = True

    def test_01_management_themes(self):
        theme = self.load_extension(
            manifest={
                'name': 'Simple theme test',
                'version': '1.0',
                'description': 'test theme',
                'theme': {
                    'images': {
                        'theme_frame': 'image1.png',
                    },
                },
            },
            files={
                'image1.png': BACKGROUND,
            },
            use_addon_manager='temporary')

        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {
                    'gecko': {
                        'id': TEST_ID,
                    },
                },
                'name': TEST_ID,
                'permissions': ['management'],
            },
            background=JS('''async function background(TEST_ID) {
    browser.management.onInstalled.addListener(info => {
      if (info.name == TEST_ID) {
        return;
      }
      browser.test.log(`${info.name} was installed`);
      browser.test.assertEq(info.type, "theme", "addon is theme");
      browser.test.sendMessage("onInstalled", info.name);
    });
    browser.management.onDisabled.addListener(info => {
      browser.test.log(`${info.name} was disabled`);
      browser.test.assertEq(info.type, "theme", "addon is theme");
      browser.test.sendMessage("onDisabled", info.name);
    });
    browser.management.onEnabled.addListener(info => {
      browser.test.log(`${info.name} was enabled`);
      browser.test.assertEq(info.type, "theme", "addon is theme");
      browser.test.sendMessage("onEnabled", info.name);
    });
    browser.management.onUninstalled.addListener(info => {
      browser.test.log(`${info.name} was uninstalled`);
      browser.test.assertEq(info.type, "theme", "addon is theme");
      browser.test.sendMessage("onUninstalled", info.name);
    });

    async function getAddon(type) {
      let addons = await browser.management.getAll();
      let themes = addons.filter(addon => addon.type === "theme");
      // Check that management.getAll returns our test extension.
      browser.test.assertTrue(
        addons.some(addon => addon.name === TEST_ID),
        `The extension ${TEST_ID} was returned by getAll.`
      );
      let found;
      for (let addon of themes) {
        browser.test.assertEq(addon.type, "theme", "addon is theme");
        if (type == "theme" && addon.name === "Simple theme test") {
          found = addon;
        } else if (type == "enabled" && addon.enabled) {
          found = addon;
        }
      }
      return found;
    }

    browser.test.onMessage.addListener(async () => {
      let theme = await getAddon("theme");
      browser.test.assertEq(
        theme.description,
        "test theme",
        "description is correct"
      );
      browser.test.assertTrue(theme.enabled, "theme is enabled");
      await browser.management.setEnabled(theme.id, false);

      theme = await getAddon("theme");

      browser.test.assertTrue(!theme.enabled, "theme is disabled");
      let addon = await getAddon("enabled");
      browser.test.assertEq(undefined, addon, "no theme is enabled");

      await browser.management.setEnabled(theme.id, true);
      theme = await getAddon("theme");
      addon = await getAddon("enabled");
      browser.test.assertEq(theme.id, addon.id, "theme is enabled");

      browser.test.sendMessage("done");
    });
  }''', f'"{TEST_ID}"'),
            use_addon_manager='temporary')
        extension.startup()

        theme.startup()
        self.is_(extension.await_message('onInstalled'), 'Simple theme test',
                 'webextension theme installed')

        extension.send_message('test')
        self.is_(extension.await_message('onDisabled'), 'Simple theme test', 'addon disabled')
        self.is_(extension.await_message('onEnabled'), 'Simple theme test', 'addon enabled')
        extension.await_message('done')

        theme.unload()
        extension.await_message('onUninstalled')
        extension.unload()
