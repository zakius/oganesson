"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_tab_text.js.

Firefox reads the selected tab's colour from the window's DOM; the port reads
the colour that the browser draws its text in."""

import base64

from extension_test_utils import FirefoxTest
from firefox import head
from harness import wait_for

# head.js
BACKGROUND = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAUAAAAFCAYAAACNbyblAAAAHElEQVQI12P4//8/w38GIAXDIBKE0DHxgljNBAAO9TXL0Y4OHwAAAABJRU5ErkJggg==')
ACCENT_COLOR = '#a14040'
TEXT_COLOR = '#fac96e'
FRAME_COLOR = [71, 105, 91]
TAB_BACKGROUND_TEXT_COLOR = [207, 221, 192, 0.9]


class ThemesTabTextTest(FirefoxTest):
    def check_tab_text(self, colors):
        page = head.colors_page(self.browser)
        extension = self.load_extension(
            manifest={
                'theme': {
                    'images': {
                        'theme_frame': 'image1.png',
                    },
                    'colors': colors,
                },
            },
            files={
                'image1.png': BACKGROUND,
            })

        extension.startup()

        wait_for(lambda: head.window_colors(page, 'tab-foreground-active-frame-active')
                 == ['#9400ff'], what="the selected tab's text colour")

        extension.unload()
        self.browser.close_target(page)

    def test_01_support_tab_text_property_css_color(self):
        self.check_tab_text({
            'frame': ACCENT_COLOR,
            'tab_background_text': TEXT_COLOR,
            'tab_text': '#9400ff',
        })

    def test_02_support_tab_text_chrome_array(self):
        self.check_tab_text({
            'frame': FRAME_COLOR,
            'tab_background_text': TAB_BACKGROUND_TEXT_COLOR,
            'tab_text': [148, 0, 255],
        })
