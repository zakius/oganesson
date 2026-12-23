"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_permissions_migrate.js.

The add-ons' code is Firefox's, but that they don't ask for data collection
permissions, which this browser's prompts don't have. extension.upgrade() is
the new version loaded over the old one. Firefox turns its permission prompt
off; here the user clicks Allow. policy.hasPermission() and canAccessURI() are
permissions.contains() in a page of the add-on. Firefox's prefs are the
settings of this browser that stand for them (FIREFOX_PREFS).

Left out: the restart of the add-on manager, which only empties a cache of
Firefox's, and test_migratePermissions_on_missing_data_collection, a test of
Gecko's ExtensionData.
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head_privacy
from firefox.head_permissions import EMPTY_PAGE, contains, request
from firefox.test_ext_browserSettings import FIREFOX_PREFS


class PermissionsMigrateTest(FirefoxTest):

    def cache_is_enabled(self):
        """cacheIsEnabled()."""
        prefs = self.browser.profile_prefs()
        return (FIREFOX_PREFS['browser.cache.disk.enable'](prefs)
                and FIREFOX_PREFS['browser.cache.memory.enable'](prefs))

    def remembers_passwords(self):
        return head_privacy.preference(self, 'signon.rememberSignons')

    def upgrade(self, extension, **data):
        """extension.upgrade()."""
        updated = self.load_extension(**data)
        updated.startup()
        extension.unload()
        return updated

    def check_permissions(self, extension):
        """checkPermissions()."""
        for name in ('webRequest', 'tabs'):
            self.is_(contains(self, extension, {'permissions': [name]}), True,
                     f'addon has {name} permission')
        for origin, expected in (('http://example.net/*', True), ('http://example.com/*', True),
                                 ('http://other.com/*', False)):
            self.is_(contains(self, extension, {'origins': [origin]}), expected,
                     f'host permission of {origin}')

    def migrated_permission_to_optional(self, manifest_version):
        """test_migrated_permission_to_optional()."""
        gecko = {'gecko': {'id': f'permission-upgrade-{manifest_version}@test'}}
        extension = self.load_extension(files=EMPTY_PAGE, manifest={
            'version': '1.0',
            'browser_specific_settings': gecko,
            'permissions': [
                'webRequest',
                'tabs',
                'http://example.net/*',
                'http://example.com/*',
            ],
        })
        extension.startup()
        self.check_permissions(extension)

        # Move to using optional permission
        updated = self.upgrade(extension, files=EMPTY_PAGE, manifest={
            'version': '2.0',
            'manifest_version': manifest_version,
            'browser_specific_settings': gecko,
            'permissions': ['tabs'],
            'host_permissions': ['http://example.net/*'],
            'optional_permissions': [
                'webRequest',
                'http://example.com/*',
                'http://other.com/*',
            ],
        })
        self.check_permissions(updated)
        updated.unload()

    def test_01_migrated_permission_to_optional_mv2(self):
        self.migrated_permission_to_optional(2)

    # Test migration of mv2 (required) to mv3 (optional) host permissions.
    def test_02_migrated_permission_to_optional_mv3(self):
        self.migrated_permission_to_optional(3)

    # This tests that settings are removed if a required permission is
    # removed. We use two settings APIs to make sure the one we keep
    # permission to is not removed inadvertantly.
    def test_03_required_permissions_removed(self):
        background = JS('''function background() {
      if (browser.browserSettings) {
        browser.browserSettings.cacheEnabled.set({ value: false });
      }
      browser.privacy.services.passwordSavingEnabled.set({ value: false });
    }''')
        manifest = {
            'browser_specific_settings': {'gecko': {'id': 'pref-test@test'}},
            'permissions': ['tabs', 'browserSettings', 'privacy', 'http://test.com/*'],
        }
        self.is_(self.remembers_passwords(), True, 'privacy setting intial value as expected')
        extension = self.load_extension(background=background, manifest=manifest)
        extension.startup()
        self.wait_reports(lambda: not self.cache_is_enabled(), 'setting is set after startup')

        updated = self.upgrade(extension, background=background, manifest={
            **manifest,
            'permissions': ['tabs'],
            'optional_permissions': ['privacy'],
        })
        self.is_(self.cache_is_enabled(), True, 'setting is reset after upgrade')
        self.is_(self.remembers_passwords(), False, 'privacy setting is still set after upgrade')
        updated.unload()

    # This tests that settings are removed if a granted permission is removed.
    def test_04_granted_permissions_removed(self):
        background = JS('''async function background() {
        browser.test.onMessage.addListener(async (msg, args) => {
          let result;
          if (msg === "permissions-request") {
            await browser.permissions.request({
              permissions: args.permissions,
              origins: [],
              data_collection: args.data_collection,
            });
            if (browser.browserSettings) {
              browser.browserSettings.cacheEnabled.set({ value: false });
            }
            browser.privacy.services.passwordSavingEnabled.set({
              value: false,
            });
          } else if (msg === "permissions-getAll") {
            result = await browser.permissions.getAll();
          } else {
            browser.test.fail(`Got unexpected test message ${msg}`);
          }
          browser.test.sendMessage(`${msg}:done`, result);
        });
      }''')
        # "tabs" is never granted, it is included to exercise the removal code
        # that called during the upgrade.
        manifest = {
            'version': '1.0',
            'browser_specific_settings': {'gecko': {'id': 'pref-test-granted@test'}},
            'optional_permissions': ['tabs', 'browserSettings', 'privacy', 'http://test.com/*'],
        }
        self.is_(self.remembers_passwords(), True, 'privacy setting intial value as expected')
        extension = self.load_extension(background=background, manifest=manifest)
        extension.startup()
        request(self, extension, 'permissions-request:done', 'permissions-request',
                {'permissions': ['browserSettings', 'privacy'], 'data_collection': []})
        self.wait_reports(lambda: not self.cache_is_enabled(), 'setting is set after startup')

        extension.send_message('permissions-getAll')
        self.is_(extension.await_message('permissions-getAll:done'),
                 {'origins': [], 'permissions': ['browserSettings', 'privacy'],
                  'data_collection': []},
                 'got the expected granted permissions')

        updated = self.upgrade(extension, background=background, manifest={
            'version': '2.0',
            'browser_specific_settings': manifest['browser_specific_settings'],
            'permissions': ['privacy'],
        })
        self.is_(self.cache_is_enabled(), True, 'setting is reset after upgrade')
        self.is_(self.remembers_passwords(), False, 'privacy setting is still set after upgrade')
        updated.send_message('permissions-getAll')
        self.is_(updated.await_message('permissions-getAll:done'),
                 {'origins': [], 'permissions': ['privacy'], 'data_collection': []},
                 'got the expected granted permissions after upgrade')
        updated.unload()
