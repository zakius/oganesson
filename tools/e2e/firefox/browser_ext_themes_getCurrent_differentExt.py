"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_getCurrent_differentExt.js.

Without an add-on's theme, Firefox's getCurrent() gives an empty theme, and
this browser's the colours of its own theme: the test checks that its images
and properties are null and its frame isn't the add-on's.

Left out: the add-on's fetch() of the other add-on's theme_frame image, in
test_getcurrent and, from a sidebar in a private window, all of
test_getcurrent_privateBrowsing. This browser gives an add-on's files to other
add-ons only through web_accessible_resources: an add-on here has the same ID
in every browser, unlike in Firefox."""

import base64

from extension_test_utils import JS, FirefoxTest

# head.js
BACKGROUND = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAUAAAAFCAYAAACNbyblAAAAHElEQVQI12P4//8/w38GIAXDIBKE0DHxgljNBAAO9TXL0Y4OHwAAAABJRU5ErkJggg==')
ACCENT_COLOR = '#a14040'
TEXT_COLOR = '#fac96e'

THEME = {
    'manifest': {
        'theme': {
            'images': {
                'theme_frame': 'image1.png',
            },
            'colors': {
                'frame': ACCENT_COLOR,
                'tab_background_text': TEXT_COLOR,
            },
        },
    },
    'files': {
        'image1.png': BACKGROUND,
    },
}


class ThemesGetCurrentDifferentExtTest(FirefoxTest):
    def test_01_getcurrent(self):
        theme = self.load_extension(**THEME)
        extension = self.load_extension(
            background=JS('''function() {
              browser.theme.onUpdated.addListener(() => {
                browser.theme.getCurrent().then(theme => {
                  browser.test.sendMessage("theme-updated", theme);
                });
              });
            }'''))

        extension.startup()

        # Testing getCurrent after static theme startup
        theme.startup()
        received_theme = extension.await_message('theme-updated')
        self.assertIn('image1.png', received_theme['images']['theme_frame'],
                      'getCurrent returns correct theme_frame image')
        self.assertEqual(received_theme['colors']['frame'], ACCENT_COLOR,
                         'getCurrent returns correct frame color')
        self.assertEqual(received_theme['colors']['tab_background_text'], TEXT_COLOR,
                         'getCurrent returns correct tab_background_text color')

        # Testing getCurrent after static theme unload
        theme.unload()
        received_theme = extension.await_message('theme-updated')
        self.assertIsNone(received_theme['images'])
        self.assertIsNone(received_theme['properties'])
        self.assertNotEqual(received_theme['colors']['frame'], ACCENT_COLOR,
                            "getCurrent returns the browser's own theme")

        extension.unload()
