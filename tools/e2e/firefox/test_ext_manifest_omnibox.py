"""Port of Firefox's
browser/components/extensions/test/xpcshell/test_ext_manifest_omnibox.js.

Firefox's normalizeManifest() is loading the add-on (normalize_manifest()).

Left out: the keywords that Firefox refuses, which begin with "?" or have white
space or a colon. Chromium refuses only an empty keyword.
"""

from extension_test_utils import FirefoxTest


class ManifestOmniboxTest(FirefoxTest):

    def test_01_accepted_keywords(self):
        # Single characters, then more than one.
        for keyword in ('a', '-', '嗨', '*', '/',
                        'aa', 'http', 'f?a', 'fa?', 'f/x', '/fx', 'fx/', 'こんにちは'):
            normalized = self.normalize_manifest({'omnibox': {'keyword': keyword}})
            self.is_(normalized['error'], None, f'{keyword}: Should not have an error')
            self.is_(normalized['errors'], [], f'{keyword}: Should not have warnings')
