"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_chromeparity.js.

The colour of an inactive window's frame is read from the same window, instead
of from one with another window in front. The port leaves out the window's
attributes lwtheme, lwtheme-image and lwtheme-brighttext, which only Firefox
has, and its CSS for the image: test_frame_image of test_firefox_add_ons.py
checks that this browser draws one."""

from extension_test_utils import FirefoxTest
from firefox import head
from firefox.head_themes import (BACKGROUND, ENCODED_IMAGE_DATA, FRAME_COLOR, load_theme,
                                 rgb_to_hex, wait_colors, wait_reset)


class ThemesChromeparityTest(FirefoxTest):
    def test_01_support_theme_frame(self):
        page = head.colors_page(self.browser)
        own_frame = head.frame_color(page)
        tab_text_color = [0, 0, 0]
        extension = load_theme(self, {
            'images': {
                'theme_frame': 'face.png',
            },
            'colors': {
                'frame': FRAME_COLOR,
                'tab_background_text': tab_text_color,
            },
        }, {'face.png': ENCODED_IMAGE_DATA})

        wait_colors(page, 'Expected correct background and text color',
                    frame_active=rgb_to_hex(FRAME_COLOR),
                    tab_foreground_inactive_frame_active=rgb_to_hex(tab_text_color))

        extension.unload()
        wait_reset(page, own_frame)

    def check_frame_inactive(self, colors, inactive, message):
        page = head.colors_page(self.browser)
        own_frame = head.frame_color(page)
        extension = load_theme(self, {
            'images': {
                'theme_frame': 'image1.png',
            },
            'colors': colors,
        }, {'image1.png': BACKGROUND})

        wait_colors(page, message, frame_active=rgb_to_hex(FRAME_COLOR),
                    frame_inactive=rgb_to_hex(inactive))

        extension.unload()
        wait_reset(page, own_frame)

    def test_02_support_theme_frame_inactive(self):
        frame_color_inactive = [255, 0, 0]
        self.check_frame_inactive({
            'frame': FRAME_COLOR,
            'frame_inactive': frame_color_inactive,
            'tab_background_text': [207, 221, 192],
        }, frame_color_inactive,
            f'Inactive window background color should be {frame_color_inactive}')

    def test_03_lack_of_theme_frame_inactive(self):
        self.check_frame_inactive({
            'frame': FRAME_COLOR,
            'tab_background_text': [207, 221, 192],
        }, FRAME_COLOR,
            "Inactive window background should not change if colors.frame_inactive isn't set")
