"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_manifest_themes.js.

Firefox's normalizeManifest() is loading the theme (normalize_manifest()).
"""

from extension_test_utils import FirefoxTest


class ManifestThemesTest(FirefoxTest):

    def test_01_manifest_themes(self):
        for key in ('images', 'colors', 'unrecognized_key'):
            normalized = self.normalize_manifest({'theme': {key: {}}})
            self.is_(normalized['error'], None, f'{key}: Should not have an error')
            expected = [f'Warning processing theme.{key}: An unexpected property was found in '
                        'the WebExtension manifest.'] if key == 'unrecognized_key' else []
            self.is_(normalized['errors'], expected, f'{key}: the manifest warnings')
