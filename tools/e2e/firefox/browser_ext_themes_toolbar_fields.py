"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_toolbar_fields.js.

The port reads the address bar's colours. It leaves out Firefox's search bar,
and the window's attributes lwt-toolbar-field and lwt-has-toolbar-color with
test_no_explicit_toolbar_field_on_dark_toolbar, which checks nothing else."""

from extension_test_utils import FirefoxTest
from firefox import head
from firefox.head_themes import (ACCENT_COLOR, BACKGROUND, TEXT_COLOR, load_theme,
                                 wait_colors, wait_reset)


class ThemesToolbarFieldsTest(FirefoxTest):
    def test_01_support_toolbar_field_properties(self):
        page = head.colors_page(self.browser)
        toolbar_field_background = '#ff00ff'
        toolbar_field_color = '#00ff00'
        toolbar_field_border = '#aaaaff'
        extension = load_theme(self, {
            'images': {
                'theme_frame': 'image1.png',
            },
            'colors': {
                'frame': ACCENT_COLOR,
                'tab_background_text': TEXT_COLOR,
                'toolbar_field': toolbar_field_background,
                'toolbar_field_text': toolbar_field_color,
                'toolbar_field_border': toolbar_field_border,
            },
        }, {'image1.png': BACKGROUND})

        wait_colors(page, 'Field background should be set.',
                    toolbar_background_subtle_emphasis=toolbar_field_background)
        wait_colors(page, 'Field color should be set.', omnibox_text=toolbar_field_color)
        wait_colors(page, 'Field border should be set.',
                    location_bar_border=toolbar_field_border)

        extension.unload()

    def check_field_text(self, field, text, shown):
        page = head.colors_page(self.browser)
        own_frame = head.frame_color(page)
        extension = load_theme(self, {
            'colors': {
                'frame': ACCENT_COLOR,
                'tab_background_text': TEXT_COLOR,
                'toolbar_field': field,
                'toolbar_field_text': text,
            },
        })

        wait_colors(page, 'Color has been set', omnibox_text=shown)

        extension.unload()
        wait_reset(page, own_frame)

    def test_02_support_toolbar_field_brighttext(self):
        self.check_field_text('#fff', '#000', '#000000')
        self.check_field_text('#000', '#fff', '#ffffff')

    def test_03_support_toolbar_field_brighttext_dark_on_dark(self):
        self.check_field_text('#000', '#111111', '#111111')

    def test_04_lwt_has_toolbar_color_attribute(self):
        page = head.colors_page(self.browser)
        own_frame = head.frame_color(page)
        toolbar_color = '#666666'
        extension = load_theme(self, {
            'colors': {
                'frame': '#333333',
                'toolbar': toolbar_color,
            },
        })

        wait_colors(page, "toolbar background should be the theme's toolbar color",
                    frame_active='#333333', toolbar=toolbar_color)

        extension.unload()
        wait_reset(page, own_frame)

        extension = load_theme(self, {
            'colors': {
                'frame': '#333333',
            },
        })

        wait_colors(page, 'the theme', frame_active='#333333')
        self.assertNotEqual(
            head.window_colors(page, 'toolbar'), [toolbar_color],
            'toolbar background should be unset when the theme omits a toolbar color')

        extension.unload()
