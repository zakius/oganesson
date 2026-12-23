"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_background_window_properties.js.

The add-on's code is Firefox's, as it is.
"""

from extension_test_utils import JS, FirefoxTest


class BackgroundWindowPropertiesTest(FirefoxTest):

    def test_01_background_window_properties(self):
        extension = self.load_extension(background=JS('''function background() {
      let expectedValues = {
        screenX: 0,
        screenY: 0,
        outerWidth: 0,
        outerHeight: 0,
      };

      for (let k in window) {
        try {
          if (k in expectedValues) {
            browser.test.assertEq(
              expectedValues[k],
              window[k],
              `should return the expected value for window property: ${k}`
            );
          } else {
            void window[k];
          }
        } catch (e) {
          browser.test.assertEq(
            null,
            e,
            `unexpected exception accessing window property: ${k}`
          );
        }
      }

      browser.test.notifyPass("background.testWindowProperties.done");
    }'''))
        extension.startup()
        extension.await_finish('background.testWindowProperties.done')
        extension.unload()
