"""What the ports of Firefox's theme tests share, from its
toolkit/components/extensions/test/browser/head.js. Firefox reads a theme's
colours from the window's DOM; the ports read those that the browser draws the
same part of the window in."""

import base64
import json

from firefox import head
from harness import wait_for

BACKGROUND = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAUAAAAFCAYAAACNbyblAAAAHElEQVQI12P4//8/w38GIAXDIBKE0DHx'
    'gljNBAAO9TXL0Y4OHwAAAABJRU5ErkJggg==')
ENCODED_IMAGE_DATA = base64.b64decode(
    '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'
    'AAAAAElFTkSuQmCC')
ACCENT_COLOR = '#a14040'
TEXT_COLOR = '#fac96e'
FRAME_COLOR = [71, 105, 91]
TAB_BACKGROUND_TEXT_COLOR = [207, 221, 192, 0.9]


def rgb_to_hex(color):
    return '#%02x%02x%02x' % tuple(color[:3])


def load_theme(test, theme, files=None):
    """An add-on whose manifest has `theme`, installed."""
    extension = test.load_extension(manifest={'theme': theme}, files=files or {})
    extension.startup()
    return extension


def wait_colors(page, what, **colors):
    """Waits until the window of `page`, from head.colors_page(), has `colors`,
    by their names in Chromium with `_` for `-`: a theme shows some time after
    its add-on starts. `what` is the check's message in Firefox."""
    names = [name.replace('_', '-') for name in colors]
    expected = [color.lower() for color in colors.values()]
    try:
        wait_for(lambda: head.window_colors(page, *names) == expected)
    except AssertionError:
        raise AssertionError(f'{what}: {names} are {head.window_colors(page, *names)}, '
                             f'not {expected}') from None


def opacity(page, name):
    """From 0 to 1, for a colour as in head.window_colors(), which leaves this
    out."""
    color = page.eval('''(async name => {
        const link = document.createElement('link');
        link.rel = 'stylesheet';
        link.href = 'chrome://theme/colors.css?sets=ui,chrome&version=opacity' + Date.now();
        await new Promise((resolve, reject) => {
            link.onload = resolve;
            link.onerror = reject;
            document.body.append(link);
        });
        const style = getComputedStyle(document.documentElement);
        const color = style.getPropertyValue(`--color-${name}`).trim();
        link.remove();
        return color;
    })(%s)''' % json.dumps(name))
    # #rrggbbaa
    return int(color[7:], 16) / 255


def wait_reset(page, own_frame):
    """Waits until the window's frame is the browser's own again."""
    wait_colors(page, 'the theme is gone', frame_active=own_frame)


def solid_svg(color, size):
    """An image in one colour, `size` px wide and high."""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}">'
            f'<rect width="100%" height="100%" fill="rgb{color}"/></svg>')


def frame_pixels(browser):
    """The screen's colours of the frame beside the tabs, where a theme's images
    show: at the left, in the middle and at the right of the window. An image
    two fifths as wide as the window reaches one of them at most."""
    # views() leaves out a view that is replaced while it reads them, as the
    # tabs' can be while a theme applies.
    tabs = wait_for(lambda: [view.bounds for view in browser.views('Tab') if view.visible],
                    what='the tabs')
    tab = max(tabs, key=lambda bounds: bounds['x'])
    y = tab['y'] + tab['height'] // 2
    width = browser.wait_view('ContentsWebView').bounds['width']
    return [browser.pixel(x, y)
            for x in (tab['x'] + tab['width'] + 100, width // 2, width - 250)]


def wait_frame_pixels(browser, what, *expected):
    """Waits until frame_pixels() are `expected`, give or take rounding."""
    def shows():
        return all(abs(a - b) <= 8 for color, other in zip(frame_pixels(browser), expected)
                   for a, b in zip(color, other))
    try:
        wait_for(shows)
    except AssertionError:
        raise AssertionError(f'{what}: the frame is {frame_pixels(browser)}, '
                             f'not {expected}') from None


def wait_logged(browser, offset, message):
    """Waits for `message` in the browser's log after `offset` bytes: an add-on's
    console messages are there, and the warnings of an unpacked theme."""
    def logged():
        with open(browser.log_path, errors='replace') as log:
            log.seek(offset)
            return message in log.read()
    wait_for(logged, what=f'"{message}" in the log')
