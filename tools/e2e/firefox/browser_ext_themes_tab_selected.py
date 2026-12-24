"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_tab_selected.js."""

from extension_test_utils import FirefoxTest
from firefox import head
from firefox.head_themes import ACCENT_COLOR, TEXT_COLOR, load_theme, wait_colors


class ThemesTabSelectedTest(FirefoxTest):
    def test_01_tab_background_color_property(self):
        page = head.colors_page(self.browser)
        tab_background_color = '#9400ff'
        extension = load_theme(self, {
            'colors': {
                'frame': ACCENT_COLOR,
                'tab_background_text': TEXT_COLOR,
                'tab_selected': tab_background_color,
            },
        })

        wait_colors(page, 'Selected tab background color should be set.',
                    tab_background_active_frame_active=tab_background_color)
        # The other tabs.
        [open_tab_color] = head.window_colors(page, 'tab-background-inactive-frame-active')
        self.assertNotEqual(open_tab_color, tab_background_color)

        extension.unload()
