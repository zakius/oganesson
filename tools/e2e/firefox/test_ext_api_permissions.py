"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_api_permissions.js.

Firefox reads the API object that its parent process makes for the add-on's
background; the port reads `browser` in the background itself."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS('''function() {
  browser.test.sendMessage("storage", typeof browser.storage);
}''')


class ApiPermissionsTest(FirefoxTest):
    def storage_type(self, permissions):
        extension = self.load_extension(
            manifest={
                'permissions': permissions,
            },
            background=BACKGROUND)
        extension.startup()
        storage = extension.await_message('storage')
        extension.unload()
        return storage

    def test_01_storage_api_without_permissions(self):
        self.assertEqual(self.storage_type([]), 'undefined',
                         'The storage API should not be initialized')

    def test_02_storage_api_with_permissions(self):
        self.assertEqual(self.storage_type(['storage']), 'object',
                         'The storage API should be initialized')
