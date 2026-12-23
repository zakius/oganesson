"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_ntp_colors.js.

Firefox reads the colours from about:newtab and about:home; the port reads the
new tab page's in the window. Chromium's new tab page has no lwt-newtab
attributes."""

from extension_test_utils import FirefoxTest
from firefox import head
from harness import wait_for

# head.js
ACCENT_COLOR = '#a14040'
TEXT_COLOR = '#fac96e'

NTP_COLORS = ('new-tab-page-background', 'new-tab-page-most-visited-tile-background',
              'new-tab-page-text')


def theme_colors(theme):
    colors = theme['colors']
    return [colors['ntp_background'], colors['ntp_card_background'], colors['ntp_text']]


class ThemesNtpColorsTest(FirefoxTest):
    prefs = {'browser': {'theme': {'color_scheme2': 1}}}  # Light.

    def check_ntp_theme(self, page, theme, expected=None):
        original = head.window_colors(page, *NTP_COLORS)
        extension = self.load_extension(manifest={'theme': theme})
        extension.startup()
        wait_for(lambda: head.frame_color(page) == ACCENT_COLOR, what='the theme')
        if expected:
            self.assertEqual(head.window_colors(page, *NTP_COLORS), expected,
                             'New tab page background, cards and text should be set.')
        extension.unload()
        wait_for(lambda: head.window_colors(page, *NTP_COLORS) == original,
                 what="the new tab page's own colours")

    def test_01_support_ntp_colors(self):
        page = head.colors_page(self.browser)
        for background, card, text in (('#add8e6', '#ffffff', '#00008b'),
                                       ('#00008b', '#000000', '#add8e6')):
            theme = {
                'colors': {
                    'frame': ACCENT_COLOR,
                    'tab_background_text': TEXT_COLOR,
                    'ntp_background': background,
                    'ntp_card_background': card,
                    'ntp_text': text,
                },
            }
            self.check_ntp_theme(page, theme, theme_colors(theme))

        # Test a theme without any new tab page colors
        self.check_ntp_theme(page, {
            'colors': {
                'frame': ACCENT_COLOR,
                'tab_background_text': TEXT_COLOR,
            },
        })
