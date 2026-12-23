"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_separators.js.

Firefox reads the colours from the window's DOM; the port reads those that the
browser draws the lines in. It leaves out that the main menu's button has no
line beside it, and the console's warning about toolbar_field_separator."""

import base64

from extension_test_utils import FirefoxTest
from firefox import head
from harness import wait_for

# head.js
BACKGROUND = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAUAAAAFCAYAAACNbyblAAAAHElEQVQI12P4//8/w38GIAXDIBKE0DHxgljNBAAO9TXL0Y4OHwAAAABJRU5ErkJggg==')
ACCENT_COLOR = '#a14040'
TEXT_COLOR = '#fac96e'


class ThemesSeparatorsTest(FirefoxTest):
    def test_01_support_separator_properties(self):
        page = head.colors_page(self.browser)
        separator_top_color = '#ff00ff'
        separator_vertical_color = '#f0000f'
        separator_field_color = '#9400ff'
        separator_bottom_color = '#3366cc'
        extension = self.load_extension(
            manifest={
                'theme': {
                    'images': {
                        'theme_frame': 'image1.png',
                    },
                    'colors': {
                        'frame': ACCENT_COLOR,
                        'tab_background_text': TEXT_COLOR,
                        'toolbar_top_separator': separator_top_color,
                        'toolbar_vertical_separator': separator_vertical_color,
                        # This property is deprecated, but left in to check it
                        # doesn't unexpectedly break the theme installation.
                        'toolbar_field_separator': separator_field_color,
                        'toolbar_bottom_separator': separator_bottom_color,
                    },
                },
            },
            files={
                'image1.png': BACKGROUND,
            })

        extension.startup()

        wait_for(lambda: head.frame_color(page) == ACCENT_COLOR, what='the theme')
        top, bookmarks, bottom = head.window_colors(
            page, 'toolbar-top-separator-frame-active',
            'bookmark-bar-separator-chrome-refresh', 'toolbar-content-area-separator')
        self.assertEqual(top, separator_top_color, 'Top separator color properly set')
        self.assertEqual(bookmarks, separator_vertical_color,
                         'Vertical separator color properly set')
        self.assertEqual(bottom, separator_bottom_color, 'Bottom separator color properly set')

        extension.unload()
