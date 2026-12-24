"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_arrowpanels.js.

Firefox opens the address bar's site panel; the port reads the colours of the
menus, and the border of the panels. A panel's background stays the browser's
own in this browser where its texts, whose colours a theme can't set, couldn't
be read on the theme's, as on this test's red."""

from extension_test_utils import FirefoxTest
from firefox import head
from firefox.head_themes import ACCENT_COLOR, BACKGROUND, TEXT_COLOR, load_theme, wait_colors


class ThemesArrowpanelsTest(FirefoxTest):
    def test_01_popup_styling(self):
        page = head.colors_page(self.browser)
        popup_background_color = '#FF0000'
        popup_text_color = '#008000'
        popup_border_color = '#0000FF'
        extension = load_theme(self, {
            'images': {
                'theme_frame': 'image1.png',
            },
            'colors': {
                'frame': ACCENT_COLOR,
                'tab_background_text': TEXT_COLOR,
                'popup': popup_background_color,
                'popup_text': popup_text_color,
                'popup_border': popup_border_color,
            },
        }, {'image1.png': BACKGROUND})

        wait_colors(page, 'Popup background color should have been themed',
                    menu_background=popup_background_color)
        wait_colors(page, 'Popup text color should have been themed',
                    menu_item_foreground=popup_text_color)
        wait_colors(page, 'Popup border color should have been themed',
                    menu_border=popup_border_color, bubble_border=popup_border_color)

        extension.unload()
