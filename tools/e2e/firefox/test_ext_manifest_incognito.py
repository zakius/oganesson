"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_manifest_incognito.js.

Firefox's normalizeManifest() is loading the add-on (normalize_manifest()).
Left out: the normalized values, which only Firefox's schemas give, and
"split", which Chromium has: Firefox falls back to "not_allowed" with a warning.
"""

from extension_test_utils import FirefoxTest


class ManifestIncognitoTest(FirefoxTest):

    def test_01_manifest_incognito(self):
        for manifest in ({'incognito': 'spanning'}, {'incognito': 'not_allowed'}, {}):
            normalized = self.normalize_manifest(manifest)
            self.is_(normalized['error'], None, f'{manifest}: Should not have an error')
            self.is_(normalized['errors'], [], f'{manifest}: Should not have warnings')

        normalized = self.normalize_manifest({'incognito': 'whatisthis'})
        self.check('incognito' in (normalized['error'] or ''),
                   f"Should have an error, got {normalized['error']}")
