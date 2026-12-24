"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_autocomplete_popup.js.

The port reads the colours of the address bar's selected suggestion, and
leaves out those of the suggestions' URLs and actions, which are the system's
link colour and Firefox's own."""

from extension_test_utils import FirefoxTest
from firefox import head
from firefox.head_themes import (ACCENT_COLOR, BACKGROUND, TEXT_COLOR, load_theme, wait_colors,
                                 wait_reset)


POPUP_COLOR_DARK = '#00A400'
POPUP_COLOR_BRIGHT = '#85A4FF'
POPUP_TEXT_COLOR_DARK = '#000000'
POPUP_TEXT_COLOR_BRIGHT = '#ffffff'
POPUP_SELECTED_COLOR = '#9400ff'
POPUP_SELECTED_TEXT_COLOR = '#09b9a6'


class ThemesAutocompletePopupTest(FirefoxTest):
    def test_01_popup_url(self):
        page = head.colors_page(self.browser)
        for background, text in ((POPUP_COLOR_BRIGHT, POPUP_TEXT_COLOR_DARK),
                                 (POPUP_COLOR_DARK, POPUP_TEXT_COLOR_BRIGHT)):
            own_frame = head.frame_color(page)
            extension = load_theme(self, {
                'images': {
                    'theme_frame': 'image1.png',
                },
                'colors': {
                    'frame': ACCENT_COLOR,
                    'tab_background_text': TEXT_COLOR,
                    'toolbar_field_focus': background,
                    'toolbar_field_text_focus': text,
                    'popup_highlight': POPUP_SELECTED_COLOR,
                    'popup_highlight_text': POPUP_SELECTED_TEXT_COLOR,
                },
            }, {'image1.png': BACKGROUND})

            wait_colors(page, 'Popup highlight color should be set',
                        omnibox_results_background_selected=POPUP_SELECTED_COLOR,
                        omnibox_results_text_selected=POPUP_SELECTED_TEXT_COLOR)

            extension.unload()
            wait_reset(page, own_frame)
