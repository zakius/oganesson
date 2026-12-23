"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_popup_background.js.

The add-ons' code is Firefox's, as it is. The clicks are real ones, on the
add-on's toolbar button, on its row in the Extensions menu (Firefox's add-ons
panel, once the button is unpinned) and on its page action's button. The
page's canvasBackgroundColor, which Firefox reads with a Gecko internal, is
the colour on the screen in the middle of the popup, which the page's empty
body fills. Left out: that Firefox's panel around the popup takes the page's
colour, which it does for its arrow and corners; this browser's popup bubble
is the page to its edges.
"""

import time

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_browserAction, head_pageAction

SET_BACKGROUND = '''color => {
    content.document.body.style.backgroundColor = color;
  }'''

GREEN = (0, 128, 0)
WHITE = (255, 255, 255)


class PopupBackgroundTest(FirefoxTest):

    def get_background(self):
        time.sleep(0.5)  # The frame with the popup's last change.
        return self.browser.pixel(*head_pageAction.popup_web_view(self).center)

    def panel(self, popup, background_check):
        """testPanel()"""
        # Test that initial background color is applied
        background_check(self.get_background())

        # Test that dynamically-changed background color is applied
        head_pageAction.alter_content(self, popup, SET_BACKGROUND, 'black')
        self.is_(self.get_background(), (0, 0, 0), 'Content should have correct background')

        # Test that non-opaque background color results in default styling
        head_pageAction.alter_content(self, popup, SET_BACKGROUND, 'rgba(1, 2, 3, .9)')

    def popup_background(self, popup, background_check):
        extension = self.load_extension(
            background=JS('''function background() {
        browser.tabs.query({ active: true, currentWindow: true }, tabs => {
          browser.pageAction.show(tabs[0].id);
        });
      }'''),

            manifest={
                'browser_action': {
                    'default_popup': 'popup.html',
                    'default_area': 'navbar',
                    'browser_style': False,
                },

                'page_action': {
                    'default_popup': 'popup.html',
                    'browser_style': False,
                },
            },

            files={
                'popup.html': popup,
            })

        extension.startup()

        # Test stand-alone browserAction popup
        page = head_browserAction.open_browser_action_panel(self, extension, pinned=True)
        self.panel(page, background_check)
        head_browserAction.close_browser_action(self, extension)

        # Test menu panel browserAction popup
        head.pin_to_toolbar(self, extension, False)

        page = head_browserAction.open_browser_action_panel(self, extension, pinned=False)
        self.panel(page, background_check)
        head_browserAction.close_browser_action(self, extension)

        # Test pageAction popup
        head.click_page_action(self, extension)
        page = head_pageAction.await_extension_panel(self, extension)
        self.panel(page, background_check)
        head_browserAction.close_browser_action(self, extension)

        extension.unload()

    def test_01_green(self):
        self.popup_background('''
        <!doctype html>
        <body style="width: 100px; height: 100px; background-color: green">
        </body>
      ''', lambda bg: self.is_(bg, GREEN, 'Initial background should be green'))

    def test_02_default(self):
        self.popup_background('''
        <!doctype html>
        <body style="width: 100px; height: 100px"">
        </body>
      ''', lambda bg: self.is_(bg, WHITE, 'Initial background should be white'))

    def test_03_light(self):
        self.popup_background('''
        <!doctype html>
        <meta name=color-scheme content=light>
        <body style="width: 100px; height: 100px;">
        </body>
      ''', lambda bg: self.is_(bg, WHITE, 'Initial background should be white'))

    def test_04_dark(self):
        self.popup_background('''
        <!doctype html>
        <meta name=color-scheme content=dark>
        <body style="width: 100px; height: 100px;">
        </body>
      ''', lambda bg: self.check(bg != WHITE, 'Initial background should not be white'))
