"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_tab_loading.js.

Firefox reads the loading indicator's colour from the window's DOM; the port
reads the colour that the browser draws it in."""

import base64

from extension_test_utils import FirefoxTest
from firefox import head
from harness import wait_for

# head.js
BACKGROUND = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAUAAAAFCAYAAACNbyblAAAAHElEQVQI12P4//8/w38GIAXDIBKE0DHxgljNBAAO9TXL0Y4OHwAAAABJRU5ErkJggg==')


class ThemesTabLoadingTest(FirefoxTest):
    def test_01_support_tab_loading_filling(self):
        page = head.colors_page(self.browser)
        tab_loading_color = '#ff0000'
        extension = self.load_extension(
            manifest={
                'theme': {
                    'images': {
                        'theme_frame': 'image1.png',
                    },
                    'colors': {
                        'frame': '#000',
                        'toolbar': '#124455',
                        'tab_background_text': '#9400ff',
                        'tab_loading': tab_loading_color,
                    },
                },
            },
            files={
                'image1.png': BACKGROUND,
            })

        extension.startup()

        wait_for(lambda: head.window_colors(page, 'tab-throbber') == [tab_loading_color],
                 what='the throbber in the theme colour')

        extension.unload()
