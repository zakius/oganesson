"""Port of Firefox's
browser/components/extensions/test/xpcshell/test_ext_settings_validate.js.

Read both settings through browserSettings. The default home page
here is about:newtab. A permanent unpacked add-on takes the place of
the manually installed XPI. Restart around each change of state, without
Gecko's Safe Mode or its checks of when API modules load."""

from extension_test_utils import FirefoxTest
from firefox.head_page_overrides import page_overrides


class SettingsTest(FirefoxTest):
    def install(self):
        self.assertEqual(page_overrides(self), ['about:newtab', 'chrome://newtab/'])
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'version': '1.0',
                'browser_specific_settings': {'gecko': {'id': 'test@mochi'}},
                'chrome_url_overrides': {'newtab': 'newtab.html'},
                'chrome_settings_overrides': {'homepage': 'https://example.com/'},
            },
            files={'newtab.html': '<!DOCTYPE html>'})
        extension.startup()
        self.check_extension_settings()
        return extension

    def check_extension_settings(self):
        home, newtab = page_overrides(self)
        self.is_(home, 'https://example.com/', 'Home page url is extension controlled')
        self.check(newtab.endswith('/newtab.html'), 'Newtab url is extension controlled')


class MissingAddonTest(SettingsTest):
    def test_settings_validated(self):
        extension = self.install()
        # Persist the installed location while the manifest is still there.
        self.restart_from_profile()
        self.browser.quit()
        extension.folder.rename(extension.folder.with_suffix('.removed'))
        self.extensions.remove(extension)
        self.permanent.remove(extension.folder)
        self.restart_from_profile()
        self.assertEqual(page_overrides(self), ['about:newtab', 'chrome://newtab/'])


class DisabledAddonTest(SettingsTest):
    def test_settings_validated_safemode(self):
        extension = self.install()
        self.restart_from_profile()
        extension.set_enabled(False)
        self.restart_from_profile()
        self.assertEqual(page_overrides(self), ['about:newtab', 'chrome://newtab/'])
        self.restart_from_profile()
        extension.set_enabled(True)
        self.restart_from_profile()
        self.check_extension_settings()
        self.restart_from_profile()
        extension.unload()
        self.restart_from_profile()
        self.assertEqual(page_overrides(self), ['about:newtab', 'chrome://newtab/'])
