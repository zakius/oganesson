"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_browserAction_incognito.js.

The add-on is Firefox's. The private windows are opened as the user opens
them (head.open_private_window()). A window has the add-on's button when its
toolbar shows it: the port counts the windows that do. It counts again after
the private windows have closed, which tells that the last button is the
public window's.
"""

from extension_test_utils import FirefoxTest
from firefox import head
from harness import wait_for


class BrowserActionIncognitoTest(FirefoxTest):

    def windows_with_button(self):
        """How many windows show the add-on's toolbar button."""
        return len({view.widget for view in self.browser.views('ToolbarActionView',
                                                              TooltipText='Generated extension')
                    if view.visible})

    def assert_windows_with_button(self, count, message):
        try:
            wait_for(lambda: self.windows_with_button() == count, timeout=5, what=message)
        except AssertionError:
            pass
        self.is_(self.windows_with_button(), count, message)

    def incognito(self, incognito_override=None):
        """testIncognito()"""
        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_area': 'navbar',
                },
            },
            incognito_override=incognito_override)

        # We test three windows, the public window, a private window prior
        # to extension start, and one created after.  This tests that CUI
        # creates the widgets (or not) as it should.
        p1 = head.open_private_window(self)
        extension.startup()
        p2 = head.open_private_window(self)

        if incognito_override == 'spanning':
            self.assert_windows_with_button(3, 'popup exists in private window')
        else:
            self.assert_windows_with_button(1, 'popup does not exist in private window')

        for page in (p2, p1):
            head.close_window(self, head.window_of(self, page))
        self.assert_windows_with_button(1, 'popup exists in non-private window')
        extension.unload()

    def test_01_browserAction_not_allowed(self):
        self.incognito()

    def test_02_browserAction_allowed(self):
        self.incognito('spanning')
