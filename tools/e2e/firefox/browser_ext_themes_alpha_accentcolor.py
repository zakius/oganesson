"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_alpha_accentcolor.js."""

from extension_test_utils import FirefoxTest
from firefox import head
from firefox.head_themes import BACKGROUND, TEXT_COLOR, load_theme, wait_colors


class ThemesAlphaAccentcolorTest(FirefoxTest):
    def test_01_alpha_frame_color(self):
        page = head.colors_page(self.browser)
        extension = load_theme(self, {
            'images': {
                'theme_frame': 'image1.png',
            },
            'colors': {
                'frame': 'rgba(230, 128, 0, 0.1)',
                'tab_background_text': TEXT_COLOR,
            },
        }, {'image1.png': BACKGROUND})

        # rgb(230, 128, 0)
        wait_colors(page, 'Window background color should be opaque', frame_active='#e68000')

        extension.unload()
