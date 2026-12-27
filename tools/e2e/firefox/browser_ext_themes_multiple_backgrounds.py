"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_multiple_backgrounds.js.

Firefox reads the images from the window's CSS; the port looks at the frame. So
its images have a colour each, and a size at which the test's places and tilings
show beside the tabs. Left out: the attributes of Firefox's window, and
test_invalid_gradient_arguments: this browser doesn't check a gradient, and
draws nothing for one that isn't valid. test_backgrounds_area looks where the
images are, which only their alignment to the bottom tells."""

from extension_test_utils import FirefoxTest
from firefox.head_themes import (FRAME_COLOR, TAB_BACKGROUND_TEXT_COLOR, frame_pixels, load_theme,
                                 solid_svg, wait_frame_pixels, wait_logged)

FRAME = tuple(FRAME_COLOR)
GREEN, BLUE, YELLOW, WHITE = (0, 160, 0), (0, 0, 160), (192, 192, 0), (255, 255, 255)
# Less high than the space above a tab's middle.
SMALL = 8


class ThemesMultipleBackgroundsTest(FirefoxTest):
    def check_backgrounds(self, what, images, properties, *expected, size=None):
        """The frame's pixels with a theme with the images face0.svg to
        face3.svg: green, blue, yellow and white."""
        own = frame_pixels(self.browser)
        size = size or self.browser.wait_view('ContentsWebView').bounds['width'] * 2 // 5
        extension = load_theme(self, {
            'images': images,
            'colors': {
                'frame': FRAME_COLOR,
                'tab_background_text': TAB_BACKGROUND_TEXT_COLOR,
            },
            'properties': properties,
        }, {f'face{i}.svg': solid_svg(color, size)
            for i, color in enumerate((GREEN, BLUE, YELLOW, WHITE))})

        wait_frame_pixels(self.browser, what, *expected)

        extension.unload()
        wait_frame_pixels(self.browser, "Styles should've reverted to their initial values.", *own)

    def test_01_support_backgrounds_position(self):
        self.check_backgrounds(
            'The backgroundPosition should use the three values provided, preceded by the '
            'default for theme_frame.', {
                'theme_frame': 'face0.svg',
                'additional_backgrounds': ['face1.svg', 'face2.svg', 'face3.svg'],
            }, {
                'additional_backgrounds_alignment': [
                    'left top',
                    'center top',
                    'right bottom',
                ],
            }, BLUE, YELLOW, GREEN)

    def test_02_support_backgrounds_repeat(self):
        self.check_backgrounds(
            'The backgroundRepeat should use the three values provided for '
            '--lwt-background-tiling, preceeded by the default for theme_frame.', {
                'theme_frame': 'face0.svg',
                'additional_backgrounds': ['face1.svg', 'face2.svg', 'face3.svg'],
            }, {
                'additional_backgrounds_tiling': ['repeat-x', 'repeat-y', 'repeat'],
            }, WHITE, WHITE, WHITE, size=SMALL)

    def test_03_support_backgrounds_gradient(self):
        gradient = (2, 3, 4)  # Between its ends.
        self.check_backgrounds(
            'The gradient should be used, interleaved with the images.', {
                'theme_frame': 'face0.svg',
                'additional_backgrounds': [
                    'face1.svg',
                    {'linear-gradient': 'to right, rgb(1, 2, 3), rgb(4, 5, 6)'},
                    'face2.svg',
                ],
            }, {
                'additional_backgrounds_tiling': ['repeat-x', 'no-repeat', 'repeat-y'],
                'additional_backgrounds_size': ['auto', '100% 100%', 'auto'],
            }, gradient, gradient, gradient, size=SMALL)

    def test_04_backgrounds_area(self):
        def check_area(area, alignment, shown):
            properties = {'additional_backgrounds_alignment': [alignment]}
            if area:
                properties['backgrounds_area'] = area
            self.check_backgrounds(
                f'{area or "unspecified"} area with {alignment} alignment.',
                {'additional_backgrounds': ['face0.svg']}, properties, FRAME, FRAME, shown)

        # An absent property and "auto" both defer to the heuristic, which only
        # moves the images to the toolbox when they're aligned along the y axis.
        for area in (None, 'auto'):
            check_area(area, 'right top', GREEN)
            check_area(area, 'right bottom', GREEN)

        # An explicit area overrides the heuristic in both directions. At the
        # bottom of the window the image doesn't reach the tabs.
        check_area('top_toolbars', 'right top', GREEN)
        check_area('window', 'right bottom', FRAME)

    def test_05_additional_images_check(self):
        offset = self.browser.log_path.stat().st_size
        self.check_backgrounds(
            'The backgroundRepeat should use the default value.', {
                'theme_frame': 'face0.svg',
            }, {
                'additional_backgrounds_tiling': ['repeat-x', 'repeat-y', 'repeat'],
            }, FRAME, FRAME, GREEN)
        wait_logged(self.browser, offset,
                    "The 'additional_backgrounds_tiling' property takes effect only when one "
                    'or more additional background images are specified')
