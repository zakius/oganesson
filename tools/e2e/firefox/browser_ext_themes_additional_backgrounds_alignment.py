"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_additional_backgrounds_alignment.js.

Firefox reads the images' places from the window's CSS; the port looks at the
frame. So its images are larger than the test's and have a colour each, and an
image at the left, in the middle or at the right shows beside the tabs."""

from extension_test_utils import FirefoxTest
from firefox.head_themes import (ACCENT_COLOR, TEXT_COLOR, frame_pixels, load_theme, solid_svg,
                                 wait_frame_pixels)

FRAME = (161, 64, 64)  # ACCENT_COLOR
GREEN, BLUE, YELLOW, WHITE = (0, 160, 0), (0, 0, 160), (192, 192, 0), (255, 255, 255)


class ThemesAdditionalBackgroundsAlignmentTest(FirefoxTest):
    def check_backgrounds(self, what, theme, *expected):
        own = frame_pixels(self.browser)
        size = self.browser.wait_view('ContentsWebView').bounds['width'] * 2 // 5
        extension = load_theme(self, {
            'colors': {
                'frame': ACCENT_COLOR,
                'tab_background_text': TEXT_COLOR,
            },
            **theme,
        }, {f'image{i}.svg': solid_svg(color, size)
            for i, color in enumerate((GREEN, BLUE, YELLOW, WHITE), 1)})

        wait_frame_pixels(self.browser, what, *expected)

        extension.unload()
        wait_frame_pixels(self.browser, 'the theme is gone', *own)

    def test_01_default_additional_backgrounds_alignment(self):
        self.check_backgrounds(
            'contains theme_frame and default lwt-background-alignment properties', {
                'images': {
                    'theme_frame': 'image1.svg',
                    'additional_backgrounds': ['image2.svg', 'image3.svg'],
                },
            }, FRAME, FRAME, GREEN)

    def test_02_additional_backgrounds_alignment(self):
        self.check_backgrounds(
            'contains theme_frame and additional_backgrounds alignment properties', {
                'images': {
                    'theme_frame': 'image1.svg',
                    'additional_backgrounds': ['image2.svg', 'image3.svg', 'image4.svg'],
                },
                'properties': {
                    'additional_backgrounds_alignment': [
                        'left bottom',
                        'center center',
                        'right top',
                    ],
                },
            }, BLUE, YELLOW, GREEN)
