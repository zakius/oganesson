"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_browserAction_disabled.js.

The add-on's code is Firefox's, as it is. clickBrowserAction() is a real
click on the add-on's button in the toolbar, or on its row in the Extensions
menu (Firefox's add-ons panel) once it is unpinned
(browser_ext_browserAction_click_types.click_browser_action()). Firefox's
synthesized click has run when the call returns; a real one takes a moment,
so the port waits for a click that counts, by the add-on's log message, and
gives one that must not count half a second. A left click on a disabled button
opens the add-on's context menu here, as in Chromium; the port closes it.

Left out: the Firefox View button, which Firefox's toolbar needs for the test,
and AccessibilityUtils, checks of Firefox's own UI.
"""

import time

from extension_test_utils import JS, FirefoxTest
from firefox import head
from firefox.browser_ext_browserAction_click_types import click_browser_action
from harness import wait_for


class BrowserActionDisabledTest(FirefoxTest):

    def clicks(self):
        """How many clicks the add-on has logged."""
        with open(self.browser.log_path, errors='replace') as log:
            return sum('Got click event' in line for line in log)

    def check_click(self, extension, expect_click, pinned=True, modifiers=None):
        """A click with `modifiers`, and then the add-on's check-clicked."""
        before = self.clicks()
        click_browser_action(self, extension, pinned, modifiers)
        if expect_click:
            wait_for(lambda: self.clicks() > before, what='the click')
        else:
            time.sleep(0.5)
            head.close_context_menu(self)
        extension.send_message('check-clicked', expect_click)
        extension.await_message('next-test')

    def test_01_disabled(self):
        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_area': 'navbar',
                },
            },

            background=JS('''function () {
      let clicked = false;

      browser.browserAction.onClicked.addListener(() => {
        browser.test.log("Got click event");
        clicked = true;
      });

      browser.test.onMessage.addListener((msg, expectClick) => {
        if (msg == "enable") {
          browser.test.log("enable browserAction");
          browser.browserAction.enable();
        } else if (msg == "disable") {
          browser.test.log("disable browserAction");
          browser.browserAction.disable();
        } else if (msg == "check-clicked") {
          browser.test.assertEq(expectClick, clicked, "got click event?");
          clicked = false;
        } else {
          browser.test.fail("Unexpected message");
        }

        browser.test.sendMessage("next-test");
      });

      browser.test.sendMessage("ready");
    }'''))

        extension.startup()
        extension.await_message('ready')

        self.check_click(extension, True)

        extension.send_message('disable')
        extension.await_message('next-test')

        self.check_click(extension, False)

        self.check_click(extension, False, modifiers={'button': 1})

        head.pin_to_toolbar(self, extension, False)

        self.check_click(extension, False, pinned=False, modifiers={'button': 1})

        head.pin_to_toolbar(self, extension, True)

        extension.send_message('enable')
        extension.await_message('next-test')

        self.check_click(extension, True)

        extension.unload()
