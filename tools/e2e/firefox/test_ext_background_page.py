"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_background_page.html.

The add-on's code is Firefox's, as it is. Firefox counts its alert windows;
here a dialog of prompt(), confirm() or alert() is a view of the browser with
a message box.
"""

from extension_test_utils import JS, FirefoxTest


class BackgroundPageTest(FirefoxTest):

    def test_01_alert_not_shown_in_background_window(self):
        extension = self.load_extension(background=JS('''function () {
            browser.test.assertEq(null, prompt(), "prompt() returns null");
            browser.test.assertFalse(confirm(), "confirm() returns false");
            alert("I am an alert in the background.");
            browser.test.notifyPass("alertCalled");
          }'''))

        self.assertEqual(self.browser.views('MessageBoxView'), [],
                         'Alerts should not be present at the start of the test.')

        extension.startup()
        extension.await_finish('alertCalled')

        self.assertEqual(self.browser.views('MessageBoxView'), [],
                         'Alerts should not be present after calling alert().')

        extension.unload()
