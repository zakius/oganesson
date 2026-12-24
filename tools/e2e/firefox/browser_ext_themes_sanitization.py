"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_sanitization.js.

Firefox paints a colour that it can't read black. This browser leaves it out,
so that the default for that place shows; the port leaves out the two tests of
that, and the one that styles Firefox's window with !important. Of the
transparent separator it reads the opacity."""

from extension_test_utils import FirefoxTest
from firefox import head
from firefox.head_themes import ACCENT_COLOR, TEXT_COLOR, load_theme, opacity, wait_colors


class ThemesSanitizationTest(FirefoxTest):
    def test_04_sanitization_transparent(self):
        page = head.colors_page(self.browser)
        extension = load_theme(self, {
            'colors': {
                'frame': ACCENT_COLOR,
                'tab_background_text': TEXT_COLOR,
                'toolbar_top_separator': 'transparent',
            },
        })

        wait_colors(page, 'the theme', frame_active=ACCENT_COLOR)
        self.assertEqual(opacity(page, 'toolbar-top-separator-frame-active'), 0,
                         'Top separator should be transparent')

        extension.unload()

    def test_05_sanitization_transparent_frame_color(self):
        page = head.colors_page(self.browser)
        extension = load_theme(self, {
            'colors': {
                'frame': 'transparent',
                'tab_background_text': TEXT_COLOR,
            },
        })

        wait_colors(page, 'Accent color should be white', frame_active='#ffffff')

        extension.unload()

    def test_06_sanitization_transparent_tab_background_text_color(self):
        page = head.colors_page(self.browser)
        extension = load_theme(self, {
            'colors': {
                'frame': ACCENT_COLOR,
                'tab_background_text': 'transparent',
            },
        })

        wait_colors(page, 'Text color should be black', frame_active=ACCENT_COLOR,
                    tab_foreground_inactive_frame_active='#000000')
        self.assertEqual(opacity(page, 'tab-foreground-inactive-frame-active'), 1)

        extension.unload()
