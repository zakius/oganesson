"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_persistence.js.

Firefox reads the theme from each window's DOM (lwtheme, lwtheme-brighttext,
the background image); the port reads the frame's colour in each window
(head.frame_color())."""

import base64

from extension_test_utils import FirefoxTest
from firefox import head
from harness import wait_for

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


class ThemesPersistenceTest(FirefoxTest):
    def test_01_multiple_windows(self):
        extension = self.load_extension(**THEME)
        extension.startup()

        page = head.colors_page(self.browser)
        wait_for(lambda: head.frame_color(page) == ACCENT_COLOR, what='the theme')

        # Now we'll open a new window to see if the theme is also applied there.
        window2 = head.colors_page(self.browser, new_window=True)
        self.assertEqual(head.frame_color(window2), ACCENT_COLOR)
        self.browser.close_window(window2.id)

        extension.unload()
