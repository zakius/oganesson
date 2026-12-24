"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_manifest_themes.js.

Firefox's normalizeManifest() is loading the theme. Left out: the warning for
the unrecognized key, and that the others have none. chrome://extensions, which
shows an add-on's manifest warnings, doesn't list themes.
"""

from extension_test_utils import FirefoxTest


class ManifestThemesTest(FirefoxTest):

    def test_01_manifest_themes(self):
        for key in ('images', 'colors', 'unrecognized_key'):
            with self.subTest(key):
                extension = self.load_extension(manifest={'theme': {key: {}}})
                # Raises when the browser refuses the manifest.
                extension.startup()
                extension.unload()
