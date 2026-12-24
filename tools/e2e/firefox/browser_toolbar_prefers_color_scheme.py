"""Port of Firefox's
browser/components/extensions/test/browser/browser_toolbar_prefers_color_scheme.js.

Firefox reads its prefs browser.theme.content-theme and .toolbar-theme. The
port reads a page's prefers-color-scheme, which is the first one's, with a
light and with a dark system. It leaves out the second one, since the browser's
own surfaces and the pages share one scheme here, and unified_theme, which sets
a pref of Firefox's. Each theme also gives a frame colour, which tells when it
shows."""

from extension_test_utils import FirefoxTest
from firefox import head
from firefox.head_themes import wait_colors, wait_reset
from harness import wait_for

DARK, LIGHT, SYSTEM = 'dark', 'light', 'as the system'

LIGHT_COLORS = {'toolbar': '#fff', 'toolbar_text': '#000'}
DARK_COLORS = {'toolbar': '#000', 'toolbar_text': '#fff'}
LIGHT_NTP = {'ntp_background': '#fff', 'ntp_text': '#000'}
DARK_NTP = {'ntp_background': '#000', 'ntp_text': '#fff'}


class ToolbarPrefersColorSchemeTest(FirefoxTest):
    system = LIGHT

    def check_theme(self, description, content, theme, dark_theme=None):
        def with_frame(theme):
            return {**theme, 'colors': {'frame': '#123456', **theme['colors']}}

        page = head.colors_page(self.browser)
        own_frame = head.frame_color(page)
        manifest = {'theme': with_frame(theme)}
        if dark_theme:
            manifest['dark_theme'] = with_frame(dark_theme)
        extension = self.load_extension(manifest=manifest)
        extension.startup()

        wait_colors(page, description, frame_active=manifest['theme']['colors']['frame'])
        dark = (self.system if content == SYSTEM else content) == DARK
        wait_for(lambda: page.eval("matchMedia('(prefers-color-scheme: dark)').matches") == dark,
                 what=f'{description}: content theme {content}')

        extension.unload()
        wait_reset(page, own_frame)
        self.browser.close_target(page)

    def test_01_dark_toolbar_dark_text(self):
        # Bug 1743010
        self.check_theme('Dark toolbar color, dark toolbar background', SYSTEM, {
            'colors': {'toolbar': 'rgb(20, 17, 26)', 'toolbar_text': 'rgb(251, 29, 78)'},
        })
        self.check_theme('Dark frame is honored', SYSTEM, {
            'colors': {'frame': '#000000', 'tab_background_text': '#000000'},
        })
        self.check_theme('Semi-transparent toolbar backgrounds are ignored.', SYSTEM, {
            'colors': {'toolbar': 'rgba(0, 0, 0, .2)', 'toolbar_text': '#000'},
        })

    def test_02_dark_theme_presence_overrides_heuristics(self):
        self.check_theme('darkTheme presence overrides heuristics', SYSTEM,
                         {'colors': DARK_COLORS}, dark_theme={'colors': DARK_COLORS})

    def test_03_color_scheme_override(self):
        self.check_theme('color_scheme overrides toolbar / toolbar_text pair (dark)', DARK, {
            'colors': LIGHT_COLORS,
            'properties': {'color_scheme': 'dark'},
        })
        self.check_theme('color_scheme overrides toolbar / toolbar_text pair (light)', LIGHT, {
            'colors': DARK_COLORS,
            'properties': {'color_scheme': 'light'},
        })
        self.check_theme('content_color_scheme overrides ntp_text / ntp_background (dark)', DARK, {
            'colors': {**LIGHT_COLORS, **LIGHT_NTP},
            'properties': {'content_color_scheme': 'dark'},
        })
        self.check_theme('content_color_scheme overrides ntp_text / ntp_background (light)', LIGHT, {
            'colors': {**LIGHT_COLORS, **DARK_NTP},
            'properties': {'content_color_scheme': 'light'},
        })
        self.check_theme('content_color_scheme system', SYSTEM, {
            'colors': {**LIGHT_COLORS, **LIGHT_NTP},
            'properties': {'content_color_scheme': 'system'},
        })
        self.check_theme('color_scheme: system override', SYSTEM, {
            'colors': {**LIGHT_COLORS, **LIGHT_NTP},
            'properties': {'color_scheme': 'system', 'content_color_scheme': 'system'},
        })


class DarkSystemToolbarPrefersColorSchemeTest(ToolbarPrefersColorSchemeTest):
    system = DARK
    browser_args = (*FirefoxTest.browser_args, '--force-dark-mode')
