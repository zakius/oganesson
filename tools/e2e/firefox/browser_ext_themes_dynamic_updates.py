"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_dynamic_updates.js.

The port reads the frame's and the tabs' colours. It leaves out the attributes
of Firefox's window and its CSS for the images: test_backgrounds of
test_firefox_add_ons.py checks that this browser draws them."""

import base64

from extension_test_utils import JS, FirefoxTest
from firefox import head
from firefox.head_themes import BACKGROUND, wait_colors, wait_reset

# BACKGROUND_1 is head.js's BACKGROUND, a simple red dot.
ACCENT_COLOR_1 = '#a14040'
TEXT_COLOR_1 = '#fac96e'
# PNG image data for the Mozilla dino head.
BACKGROUND_2 = (
    'iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAAABGdBTUEAAK/INwWK6QAAABl0RVh0U29m'
    'dHdhcmUAQWRvYmUgSW1hZ2VSZWFkeXHJZTwAAAHWSURBVHjaYvz//z8DJQAggJiQOe/fv2fv7Oz8rays'
    '/N+VkfG/iYnJfyD/1+rVq7ffu3dPFpsBAAHEAHIBCJ85c8bN2Nj4vwsDw/8zQLwKiO8CcRoQu0DxqlWr'
    'dsHUwzBAAIGJmTNnPgYa9j8UqhFElwPxf2MIDeIrKSn9FwSJoRkAEEAM0DD4DzMAyPi/G+QKY4hh5WAX'
    'Gf8PDQ0FGwJ22d27CjADAAIIrLmjo+MXA9R2kAHvGBA2wwx6B8W7od6CeQcggKCmCEL8bgwxYCbUIGTD'
    'VkHDBia+CuotgACCueD3TDQN75D4xmAvCoK9ARMHBzAw0AECiBHkAlC0Mdy7x9ABNA3obAZXIAa6iKEc'
    'GlMVQHwWyjYuL2d4v2cPg8vZswx7gHyAAAK7AOif7SAbOqCmn4Ha3AHFsIDtgPq/vLz8P4MSkJ2W9h8g'
    'gBjevXvHDo4FQUQg/kdypqCg4H8lUIACnQ/SOBMYI8bAsAJFPcj1AAEEjwVQqLpAbXmH5BJjqI0gi9DT'
    'AAgDBBCcAVLkgmQ7yKCZxpCQxqUZhAECCJ4XgMl493ug21ZD+aDAXH0WLM4A9MZPXJkJIIAwTAR5pQMa'
    'laCABQUULttBGCCAGCnNzgABBgAMJ5THwGvJLAAAAABJRU5ErkJggg==')
ACCENT_COLOR_2 = '#03fe03'
TEXT_COLOR_2 = '#0ef325'


class ThemesDynamicUpdatesTest(FirefoxTest):
    def check_updates(self, themes, files):
        extension = self.load_extension(
            manifest={
                'permissions': ['theme'],
            },
            files=files,
            background=JS('''function() {
              browser.test.onMessage.addListener((msg, details) => {
                if (msg === "update-theme") {
                  browser.theme.update(details).then(() => {
                    browser.test.sendMessage("theme-updated");
                  });
                } else {
                  browser.theme.reset().then(() => {
                    browser.test.sendMessage("theme-reset");
                  });
                }
              });
            }'''))
        page = head.colors_page(self.browser)
        own_frame = head.frame_color(page)
        extension.startup()

        for theme in themes:
            extension.send_message('update-theme', theme)
            extension.await_message('theme-updated')
            wait_colors(page, 'Expected correct accent and text color',
                        frame_active=theme['colors']['frame'],
                        tab_foreground_inactive_frame_active=theme['colors'][
                            'tab_background_text'])

        extension.send_message('reset-theme')
        extension.await_message('theme-reset')
        wait_reset(page, own_frame)

        extension.unload()

    def test_01_dynamic_theme_updates(self):
        self.check_updates([{
            'images': {
                'additional_backgrounds': ['image1.png'],
            },
            'properties': {
                'additional_backgrounds_alignment': ['right center'],
            },
            'colors': {
                'frame': ACCENT_COLOR_1,
                'tab_background_text': TEXT_COLOR_1,
            },
        }, {
            'images': {
                'theme_frame': 'image2.png',
            },
            'colors': {
                'frame': ACCENT_COLOR_2,
                'tab_background_text': TEXT_COLOR_2,
            },
        }], {
            'image1.png': BACKGROUND,
            'image2.png': base64.b64decode(BACKGROUND_2),
        })

    def test_02_dynamic_theme_updates_with_data_url(self):
        data_url = 'data:image/png;base64,'
        self.check_updates([{
            'images': {
                'theme_frame': data_url + base64.b64encode(BACKGROUND).decode(),
            },
            'colors': {
                'frame': ACCENT_COLOR_1,
                'tab_background_text': TEXT_COLOR_1,
            },
        }, {
            'images': {
                'theme_frame': data_url + BACKGROUND_2,
            },
            'colors': {
                'frame': ACCENT_COLOR_2,
                'tab_background_text': TEXT_COLOR_2,
            },
        }], {})
