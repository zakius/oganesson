"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_sidebars.js.

The port reads the background and the text colour of the browser's own side
panels, with a light browser. A side panel has more texts than sidebar_text
colours, so a sidebar colour on which those couldn't be read stays out, and the
theme's text with it: the port checks that for the test's dark sidebar, where
Firefox shows both. Left out: sidebar_highlight, sidebar_highlight_text and
sidebar_border, which nothing in this browser's side panels shows, and the
attributes of Firefox's window."""

from extension_test_utils import FirefoxTest
from firefox import head
from firefox.head_themes import ACCENT_COLOR, load_theme, wait_colors

PANEL = ('side-panel-content-background', 'side-panel-card-primary-foreground')


class ThemesSidebarsTest(FirefoxTest):
    prefs = {'browser': {'theme': {'color_scheme2': 1}}}  # Light.

    def test_01_support_sidebar_colors(self):
        page = head.colors_page(self.browser)
        original = head.window_colors(page, *PANEL)
        for background, text in (
                ('#fafad2', '#2f4f4f'),  # lightgoldenrodyellow, darkslategrey
                ('#fffafa', '#663399')):  # snow, rebeccapurple
            extension = load_theme(self, {
                'colors': {
                    'sidebar': background,
                    'sidebar_text': text,
                },
            })

            wait_colors(page, 'Sidebar background and text color should be set.',
                        side_panel_content_background=background,
                        side_panel_card_primary_foreground=text)

            extension.unload()
            wait_colors(page, 'Sidebar background and text color should be reset.',
                        side_panel_content_background=original[0],
                        side_panel_card_primary_foreground=original[1])

        extension = load_theme(self, {
            'colors': {
                'frame': ACCENT_COLOR,
                'sidebar': '#8b4513',  # saddlebrown
                'sidebar_text': '#ffa07a',  # lightsalmon
            },
        })
        wait_colors(page, 'the theme', frame_active=ACCENT_COLOR)
        self.assertNotIn('#8b4513', head.window_colors(page, *PANEL), 'a sidebar too dark')
        self.assertNotIn('#ffa07a', head.window_colors(page, *PANEL), 'its text')
        extension.unload()
