"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_tab_line.js.

Firefox reads the outline of the selected tab from the window's DOM; the port
reads the colour that the browser draws that outline in."""

from extension_test_utils import FirefoxTest
from firefox import head
from harness import wait_for

ACCENT_COLOR = '#a14040'  # head.js


class ThemesTabLineTest(FirefoxTest):
    def test_01_support_tab_line(self):
        window = head.colors_page(self.browser, new_window=True)
        tab_line_color = '#ff0000'
        extension = self.load_extension(
            manifest={
                'theme': {
                    'colors': {
                        'frame': ACCENT_COLOR,
                        'tab_background_text': '#000',
                        'tab_line': tab_line_color,
                    },
                },
            })

        extension.startup()

        wait_for(lambda: head.window_colors(window, 'tab-outline') == [tab_line_color],
                 what='the tab line in the outline of the tab')

        extension.unload()
        self.browser.close_window(window.id)
