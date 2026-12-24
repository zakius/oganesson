"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_popup_select.js.

The add-on's code is Firefox's, as it is. https://example.com is a local
HTTPS server here. The clicks are real ones, on the add-on's buttons in the
toolbar and the location bar and on the <select>. Its list is a window of its
own on the screen (Chromium's page popup), the one that comes with the click,
and Escape closes it. Firefox adds its list's CSS margins to where the list
belongs; Chromium's has none, and puts its list at the nearest whole pixel,
where Firefox drops the fraction. The test runs on X11 (xwininfo). Left out: the
setup for macOS.
"""

import re
import subprocess

from extension_test_utils import JS
from firefox import head, head_browserAction, head_pageAction
from harness import wait_for


def screen_windows(test):
    """The X11 windows on the screen: {id: (left, top, width, height)}."""
    out = subprocess.run(['xwininfo', '-root', '-children'], env=test.browser.env(),
                         capture_output=True, text=True, check=True).stdout
    return {match[1]: (int(match[4]), int(match[5]), int(match[2]), int(match[3]))
            for match in re.finditer(r'^\s+(0x[0-9a-f]+) .*?(\d+)x(\d+)\+-?\d+\+-?\d+'
                                     r'\s+\+(-?\d+)\+(-?\d+)$', out, re.M)}


def open_select(test, x, y):
    """A click at (x, y) on the screen, on a <select>, and
    waitForSelectPopupShown(): the place of the list's window."""
    before = screen_windows(test)
    test.browser.xdotool('mousemove', str(x), str(y), 'click', '1')

    def new_window():
        return next((place for window, place in screen_windows(test).items()
                     if window not in before and place[2] > 1), None)
    return wait_for(new_window, what="the <select>'s list")


def close_select(test):
    """selectPopup.hidePopup(): Escape, which the list takes. The browser window
    needs the input focus since before the popup opened
    (head.focus_browser_window())."""
    windows = len(screen_windows(test))
    test.browser.xdotool('key', 'Escape')
    wait_for(lambda: len(screen_windows(test)) < windows, what="the <select>'s list to close")


class PopupSelectTest(head.HttpsTest):
    wayland = False

    def panel(self, popup):
        """testPanel()"""
        rect = popup.eval('''(() => {
      let elem = document.getElementById("select");
      let r = elem.getBoundingClientRect();

      return { left: r.left, bottom: r.bottom, x: r.x + r.width / 2, y: r.y + r.height / 2 };
    })()''', gesture=False)
        view = head_pageAction.popup_web_view(self).bounds

        left, top, _, _ = open_select(self, view['x'] + int(rect['x']), view['y'] + int(rect['y']))

        self.is_(left, int(view['x'] + rect['left'] + 0.5), 'Select popup has the correct x origin')
        self.is_(top, int(view['y'] + rect['bottom'] + 0.5), 'Select popup has the correct y origin')

        # Close the select popup before proceeding to the next test.
        close_select(self)

    def test_01_popup_select_popup(self):
        tab = self.open_tab('https://example.com')
        self.addCleanup(self.browser.close_target, tab)

        extension = self.load_extension(
            background=JS('''function background() {
      browser.tabs.query({ active: true, currentWindow: true }, tabs => {
        browser.pageAction.show(tabs[0].id);
      });
    }'''),

            manifest={
                'browser_action': {
                    'default_popup': 'popup.html',
                    'browser_style': False,
                },

                'page_action': {
                    'default_popup': 'popup.html',
                    'browser_style': False,
                },
            },

            files={
                'popup.html': '''<!DOCTYPE html>
        <html>
          <head><meta charset="utf-8"></head>
          <body style="width: 300px; height: 300px;">
            <div style="text-align: center">
              <select id="select">
                <option>Foo</option>
                <option>Bar</option>
                <option>Baz</option>
              </select>
            </div>
          </body>
        </html>''',
            })

        extension.startup()

        # Test browserAction popup
        head.focus_browser_window(self)
        popup = head_browserAction.open_browser_action_panel(self, extension, pinned=True)
        self.panel(popup)
        head_browserAction.close_browser_action(self, extension)

        # Test pageAction popup
        head.click_page_action(self, extension)
        popup = head_pageAction.await_extension_panel(self, extension)
        self.panel(popup)
        head_browserAction.close_browser_action(self, extension)

        extension.unload()
