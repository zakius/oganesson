"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_themes_validation.js.

Firefox's loop goes over the list's indexes, so its themes have a property named
"0", "1" and so on; the port loads those, and the themes with the properties that
the list names too."""

from extension_test_utils import FirefoxTest

INVALID_PROPS = ('page_action', 'browser_action', 'background', 'permissions', 'omnibox',
                 'commands')
# The properties that require additional information.
VALUES = {
    'background': {'scripts': ['background.js']},
    'permissions': ['tabs'],
    'omnibox': {'keyword': 'test'},
}


class ThemesValidationTest(FirefoxTest):

    def check_theme_with_invalid_properties(self, *invalid_props):
        """testThemeWithInvalidProperties()."""
        extension = self.load_extension(
            manifest={'theme': {}, **{prop: VALUES.get(prop, {}) for prop in invalid_props}},
            files={'background.js': ''})
        with self.assertRaisesRegex(RuntimeError, 'Unexpected property', msg=invalid_props):
            extension.startup()

    def test_01_that_theme_with_invalid_properties_fails_to_load(self):
        for index, prop in enumerate(INVALID_PROPS):
            self.check_theme_with_invalid_properties(str(index))
            self.check_theme_with_invalid_properties(prop)
        self.check_theme_with_invalid_properties(*INVALID_PROPS)
