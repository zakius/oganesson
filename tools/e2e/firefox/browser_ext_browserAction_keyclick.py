"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_browserAction_keyclick.js.

The add-on's code is Firefox's, as it is. The button gets the keyboard focus
as the user gives it (head.focus_toolbar_view()). Then the port presses Space,
as Firefox does, and lets it go a moment later.
"""

import time

from extension_test_utils import JS, FirefoxTest
from firefox import head
from harness import wait_for


class BrowserActionKeyclickTest(FirefoxTest):

    # This test verifies that pressing enter while a page action is focused
    # triggers the action once and only once.
    def test_01_key_browser_action(self):
        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_area': 'navbar',
                },
            },

            background=JS('''async function background() {
      let counter = 0;

      browser.browserAction.onClicked.addListener(() => {
        counter++;
      });

      browser.test.onMessage.addListener(async msg => {
        browser.test.assertEq(
          "checkCounter",
          msg,
          "expected check counter message"
        );
        browser.test.sendMessage("counter", counter);
      });

      browser.test.sendMessage("ready");
    }'''))

        extension.startup()
        extension.await_message('ready')

        def counter():
            extension.send_message('checkCounter')
            return extension.await_message('counter')

        head.focus_toolbar_view(self, head.action_button(self))
        self.browser.xdotool('keydown', 'space')
        time.sleep(0.1)
        self.browser.xdotool('keyup', 'space')

        wait_for(counter, what='the key to trigger the button')
        # Time for a second click, if the key made one.
        time.sleep(0.5)
        self.is_(counter(), 1, 'Key only triggered button once')

        extension.unload()
