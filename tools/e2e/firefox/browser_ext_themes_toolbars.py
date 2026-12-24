"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_toolbars.js.

The toolbars here are the address bar's and the bookmarks bar."""

from extension_test_utils import FirefoxTest
from firefox import head
from firefox.head_themes import ACCENT_COLOR, TEXT_COLOR, load_theme, rgb_to_hex, wait_colors


class ThemesToolbarsTest(FirefoxTest):
    def test_01_support_toolbar_property(self):
        page = head.colors_page(self.browser)
        toolbar_color = '#ff00ff'
        toolbar_text_color = '#9400ff'
        extension = load_theme(self, {
            'colors': {
                'frame': ACCENT_COLOR,
                'tab_background_text': TEXT_COLOR,
                'toolbar': toolbar_color,
                'toolbar_text': toolbar_text_color,
            },
        })

        wait_colors(page, 'Toolbar background and text color should be set.',
                    toolbar=toolbar_color, toolbar_text=toolbar_text_color,
                    bookmark_bar_foreground=toolbar_text_color)
        wait_colors(page, 'Selected tab text color should be set.',
                    tab_foreground_active_frame_active=toolbar_text_color)

        extension.unload()

    def test_02_bookmark_text_property(self):
        page = head.colors_page(self.browser)
        toolbar_color = [255, 0, 255]
        toolbar_text_color = [48, 0, 255]
        extension = load_theme(self, {
            'colors': {
                'frame': ACCENT_COLOR,
                'tab_background_text': TEXT_COLOR,
                'toolbar': toolbar_color,
                'bookmark_text': toolbar_text_color,
            },
        })

        text = rgb_to_hex(toolbar_text_color)
        wait_colors(page, 'bookmark_text should be an alias for toolbar_text',
                    toolbar_text=text, bookmark_bar_foreground=text)
        wait_colors(page, 'Selected tab text color should be set.',
                    tab_foreground_active_frame_active=text)

        extension.unload()
