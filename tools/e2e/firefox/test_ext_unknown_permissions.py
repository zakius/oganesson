"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_unknown_permissions.js.

The port reads the add-on's permissions with permissions.getAll(), and leaves
out the ones with chrome://favicon/, which Chromium knows. The warning for an
unknown permission has Chromium's text."""

from extension_test_utils import JS, FirefoxTest


class UnknownPermissionsTest(FirefoxTest):
    def test_01_unknown_permissions(self):
        extension = self.load_extension(
            manifest={
                'permissions': [
                    'activeTab',
                    'fooUnknownPermission',
                    'http://*/',
                ],
                'optional_permissions': ['https://example.com/'],
            },
            background=JS('''async function() {
              let { permissions } = await browser.permissions.getAll();
              browser.test.sendMessage("permissions", permissions);
            }'''))
        extension.startup()

        self.assertEqual(extension.await_message('permissions'), ['activeTab'])
        warnings = self.browser.install_warnings(extension.id)
        self.assertTrue([warning for warning in warnings if 'fooUnknownPermission' in warning],
                        'Got expected error for "fooUnknownPermission"')

        extension.unload()
