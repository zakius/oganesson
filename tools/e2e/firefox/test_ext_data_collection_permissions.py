"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_data_collection_permissions.js.

The manifests are Firefox's. Firefox's test reads its parsed manifest; the
port loads each add-on and reads what the user and the add-on see of it: the
install warnings that chrome://extensions shows, and permissions.getAll(),
which leaves "none" out, as in Firefox.

Left out: test_requested_permissions, which reads what Firefox's install prompt
gets of the manifest (FirefoxXpiInstallTest checks this browser's prompt and its
checkbox for "technicalAndInteraction"), and
test_permissions_have_localization_strings, a test of Firefox's string files.
"""

from extension_test_utils import FirefoxTest
from firefox.head_permissions import EMPTY_PAGE

PATH = 'browser_specific_settings.gecko.data_collection_permissions'


class DataCollectionPermissionsTest(FirefoxTest):

    def load(self, data_collection_permissions):
        """The add-on's install warnings, and its data collection permissions."""
        extension = self.load_extension(
            manifest={'browser_specific_settings': {'gecko': {
                'data_collection_permissions': data_collection_permissions}}},
            files=EMPTY_PAGE)
        extension.startup()
        warnings = self.browser.install_warnings(extension.id)
        page = self.open_tab(f'chrome-extension://{extension.id}/empty.html')
        permissions = page.eval('browser.permissions.getAll()')
        self.browser.close_target(page)
        extension.unload()
        self.is_((permissions['permissions'], permissions['origins']), ([], []),
                 'Expected no other permissions')
        return warnings, permissions['data_collection']

    def test_01_none_is_exclusive(self):
        warnings, data_collection = self.load({'required': ['none', 'locationInfo']})
        self.is_(warnings, [
            f'Reading manifest: Warning processing {PATH}.required: '
            'Data collection permission "none" is ignored because other data collection '
            'permissions have been specified. Either remove "none" from the required list, '
            'or do not include other required data collection permissions.'],
            'Expected a warning about "none" being listed with other perms')
        self.is_(data_collection, ['locationInfo'], 'Got the expected data collection permissions')

    def test_02_none_cannot_be_optional(self):
        warnings, data_collection = self.load({'optional': ['none']})
        self.check(len(warnings) == 1 and
                   f'Error processing {PATH}.optional.0: Value "none" must either: be one of'
                   in warnings[0],
                   'Expected a warning about "none" being unknown in optional data collection '
                   f'permissions: {warnings}')
        self.is_(data_collection, [], 'Expected "none" to have been filtered out')

    def test_03_required_permissions(self):
        for data_collection_permissions, expected in (
                ({}, []),
                ({'required': [], 'optional': []}, []),
                ({'required': ['none']}, []),
                ({'optional': ['healthInfo']}, []),
                ({'required': ['locationInfo'], 'optional': ['healthInfo']}, ['locationInfo']),
                ({'required': ['bookmarksInfo', 'invalid']}, ['bookmarksInfo']),
                ({'optional': ['technicalAndInteraction']}, [])):
            _, data_collection = self.load(data_collection_permissions)
            self.is_(data_collection, expected, 'Expected data collection permissions')

    def test_04_allow_unknown_props(self):
        warnings, _ = self.load({'required': ['none'], 'unknown_prop': True})
        self.is_(warnings, [
            f'Reading manifest: Warning processing {PATH}.unknown_prop: '
            'An unexpected property was found in the WebExtension manifest.'],
            'Expected a warning about the unknown property')
