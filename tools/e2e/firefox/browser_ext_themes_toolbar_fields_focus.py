"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_toolbar_fields_focus.js.

Firefox gives its address bar the attribute for the focus and reads its style;
the port reads the colours that the browser draws the address bar in while it is
in use, and while it isn't. test_field_in_use_and_find_bar of
test_firefox_add_ons.py looks at the address bar itself. A translucent
toolbar_field_focus lies over toolbar_field, so the port reads the opaque colour
of both."""

from extension_test_utils import FirefoxTest
from firefox import head
from firefox.head_themes import load_theme, wait_colors


class ThemesToolbarFieldsFocusTest(FirefoxTest):
    def test_01_toolbar_field_focus(self):
        page = head.colors_page(self.browser)
        toolbar_field_background = '#FF00FF'
        toolbar_field_color = '#00FF00'
        toolbar_focus_background = '#FF0000'
        toolbar_focus_text = '#9400FF'
        toolbar_focus_border = '#FFFFFF'
        extension = load_theme(self, {
            'colors': {
                'frame': '#FF0000',
                'tab_background_color': '#ffffff',
                'toolbar_field': toolbar_field_background,
                'toolbar_field_text': toolbar_field_color,
                'toolbar_field_focus': toolbar_focus_background,
                'toolbar_field_text_focus': toolbar_focus_text,
                'toolbar_field_border_focus': toolbar_focus_border,
            },
        })

        wait_colors(page, 'Background Color is changed',
                    omnibox_results_background=toolbar_focus_background)
        wait_colors(page, 'Text Color is changed', omnibox_text=toolbar_focus_text)
        wait_colors(page, 'Focus ring color', location_bar_focus_ring=toolbar_focus_border)

        wait_colors(page, 'Background Color is set back to initial',
                    toolbar_background_subtle_emphasis=toolbar_field_background)
        wait_colors(page, 'Text Color is set back to initial',
                    location_bar_text=toolbar_field_color)
        extension.unload()

    def test_02_toolbar_field_focus_low_alpha(self):
        page = head.colors_page(self.browser)
        extension = load_theme(self, {
            'colors': {
                'frame': '#FF0000',
                'tab_background_color': '#ffffff',
                'toolbar_field': '#FF00FF',
                'toolbar_field_text': '#00FF00',
                'toolbar_field_focus': 'rgba(0, 0, 255, 0.4)',
                'toolbar_field_text_focus': 'red',
                'toolbar_field_border_focus': '#FFFFFF',
            },
        })

        wait_colors(page, 'Text color has been overridden to match background',
                    omnibox_text='#ffffff', location_bar_text='#00ff00')
        # A tenth of #ff00ff under blue.
        self.assertIn(head.window_colors(page, 'omnibox-results-background')[0],
                      ('#1900ff', '#1a00ff'),
                      'Background color has minimum opacity enforced')

        extension.unload()
