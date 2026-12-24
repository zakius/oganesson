"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_findbar.js.

The port reads the colours that the browser draws the find bar in.
test_field_in_use_and_find_bar of test_firefox_add_ons.py looks at the bar
itself. In Firefox the frame's colour is under the find bar's toolbar colour, and
the test reads the lower one; the find bar has only one here, the toolbar's. Left
out: the borders of its buttons, and frame_inactive in a window without the
focus, since the toolbar's colour doesn't depend on that here."""

from extension_test_utils import FirefoxTest
from firefox import head
from firefox.head_themes import ACCENT_COLOR, BACKGROUND, TEXT_COLOR, load_theme, wait_colors


class ThemesFindbarTest(FirefoxTest):
    def check_colors(self, colors, images=None, **expected):
        page = head.colors_page(self.browser)
        theme = {
            'colors': {
                'frame': ACCENT_COLOR,
                'tab_background_text': TEXT_COLOR,
                **colors,
            },
        }
        if images:
            theme['images'] = images
        extension = load_theme(self, theme, {'image1.png': BACKGROUND})

        wait_colors(page, 'the colours of the find bar', **expected)

        extension.unload()

    def check_toolbar_properties(self, images=None):
        toolbar_color = '#ff00ff'
        toolbar_text_color = '#9400ff'
        self.check_colors({'toolbar': toolbar_color, 'bookmark_text': toolbar_text_color}, images,
                          find_bar_background=toolbar_color,
                          find_bar_match_count=toolbar_text_color,
                          find_bar_button_icon=toolbar_text_color)

    def check_toolbar_field_properties(self, images=None):
        toolbar_field_color = '#ff00ff'
        toolbar_field_text_color = '#9400ff'
        self.check_colors({'toolbar_field': toolbar_field_color,
                           'toolbar_field_text': toolbar_field_text_color}, images,
                          find_bar_textfield_background=toolbar_field_color,
                          find_bar_foreground=toolbar_field_text_color)

    def test_01_support_toolbar_properties_on_findbar(self):
        self.check_toolbar_properties()

    def test_02_support_toolbar_field_properties_on_findbar(self):
        self.check_toolbar_field_properties()

    def test_03_toolbar_properties_on_findbar_with_theme_frame(self):
        self.check_toolbar_properties({'theme_frame': 'image1.png'})

    def test_04_toolbar_field_properties_on_findbar_with_theme_frame(self):
        self.check_toolbar_field_properties({'theme_frame': 'image1.png'})
