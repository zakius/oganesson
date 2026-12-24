"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_manifest_minimum_opera_version.js.

Firefox's normalizeManifest() is loading the add-on (normalize_manifest()).
"""

from extension_test_utils import FirefoxTest


class ManifestMinimumOperaVersionTest(FirefoxTest):

    def test_01_manifest_minimum_opera_version(self):
        normalized = self.normalize_manifest({'minimum_opera_version': '48'})
        self.is_(normalized['error'], None, 'Should not have an error')
        self.is_(normalized['errors'], [], 'Should not have warnings')
