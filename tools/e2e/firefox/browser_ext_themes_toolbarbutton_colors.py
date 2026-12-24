"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_toolbarbutton_colors.js.

This browser paints these colours over the button's icon, so it draws them
translucent; the port compares them without their opacity."""

from extension_test_utils import FirefoxTest
from firefox import head
from firefox.head_themes import ACCENT_COLOR, BACKGROUND, TEXT_COLOR, load_theme, wait_colors


class ThemesToolbarbuttonColorsTest(FirefoxTest):
    def test_01_button_background_properties(self):
        page = head.colors_page(self.browser)
        button_background_active = '#FFFFFF'
        button_background_hover = '#59CBE8'
        extension = load_theme(self, {
            'images': {
                'theme_frame': 'image1.png',
            },
            'colors': {
                'frame': ACCENT_COLOR,
                'tab_background_text': TEXT_COLOR,
                'button_background_active': button_background_active,
                'button_background_hover': button_background_hover,
            },
        }, {'image1.png': BACKGROUND})

        wait_colors(page, 'Toolbar button hover background is set.',
                    toolbar_ink_drop_hover=button_background_hover)
        wait_colors(page, 'Toolbar button active background is set!',
                    toolbar_ink_drop_ripple=button_background_active)

        extension.unload()
