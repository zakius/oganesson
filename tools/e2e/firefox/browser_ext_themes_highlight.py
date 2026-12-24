"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_highlight.js.

The port reads the address bar's colours. It leaves out the find bar, whose
selection keeps the browser's colours here, and Firefox's search bar."""

from extension_test_utils import FirefoxTest
from firefox import head
from firefox.head_themes import load_theme, wait_colors


class ThemesHighlightTest(FirefoxTest):
    def test_01_support_selection(self):
        page = head.colors_page(self.browser)
        highlight_text_color = '#9400FF'
        highlight_color = '#F89919'
        extension = load_theme(self, {
            'colors': {
                'toolbar_field_highlight': highlight_color,
                'toolbar_field_highlight_text': highlight_text_color,
            },
        })

        wait_colors(page, 'Input selection background should be set.',
                    omnibox_selection_background=highlight_color)
        wait_colors(page, 'Input selection color should be set.',
                    omnibox_selection_foreground=highlight_text_color)

        extension.unload()
