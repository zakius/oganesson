"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_toolbarbutton_icons.js.

The port leaves out icons_attention, which this browser doesn't show."""

from extension_test_utils import FirefoxTest
from firefox import head
from firefox.head_themes import ACCENT_COLOR, BACKGROUND, TEXT_COLOR, load_theme, wait_colors


class ThemesToolbarbuttonIconsTest(FirefoxTest):
    def check_icons(self, colors, expected, message):
        page = head.colors_page(self.browser)
        extension = load_theme(self, {
            'images': {
                'theme_frame': 'image1.png',
            },
            'colors': {
                'frame': ACCENT_COLOR,
                'tab_background_text': TEXT_COLOR,
                **colors,
            },
        }, {'image1.png': BACKGROUND})

        wait_colors(page, message, toolbar_button_icon=expected)

        extension.unload()

    def test_01_icons_properties(self):
        icons_color = '#001b47'
        self.check_icons({
            'icons': icons_color,
            'icons_attention': '#44ba77',
        }, icons_color, 'Buttons fill color set!')

    def test_02_no_icons_properties(self):
        self.check_icons({}, TEXT_COLOR,
                         'Button fill color should be currentColor when no icon color specified.')
