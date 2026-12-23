"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_lwtsupport.js.

Firefox reads the default theme's colours from the window's DOM; the port
checks that the frame doesn't have the deprecated key's colour."""

import base64

from extension_test_utils import FirefoxTest
from firefox import head
from harness import wait_for

# head.js
BACKGROUND = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAUAAAAFCAYAAACNbyblAAAAHElEQVQI12P4//8/w38GIAXDIBKE0DHxgljNBAAO9TXL0Y4OHwAAAABJRU5ErkJggg==')
ACCENT_COLOR = '#a14040'
TEXT_COLOR = '#fac96e'


class ThemesLwtSupportTest(FirefoxTest):
    def test_01_deprecated_lwt_properties_ignored(self):
        page = head.colors_page(self.browser)
        own_color = head.frame_color(page)
        extension = self.load_extension(
            manifest={
                'theme': {
                    'images': {
                        'headerURL': 'image1.png',
                    },
                    'colors': {
                        'accentcolor': ACCENT_COLOR,
                        'textcolor': TEXT_COLOR,
                    },
                },
            },
            files={
                'image1.png': BACKGROUND,
            })

        extension.startup()

        # The theme is there, with the default colours.
        wait_for(lambda: head.frame_color(page) != own_color, what='the theme')
        self.assertNotEqual(head.frame_color(page), ACCENT_COLOR,
                            'Expected default theme background color')

        extension.unload()
        wait_for(lambda: head.frame_color(page) == own_color, what='the theme to go')
