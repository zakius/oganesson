"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_background_generated_reload.js.

The add-on's code is Firefox's, as it is.
"""

from extension_test_utils import JS, FirefoxTest


class BackgroundGeneratedReloadTest(FirefoxTest):

    def test_01_reload_generated_background_page(self):
        extension = self.load_extension(background=JS('''function background() {
      if (location.hash !== "#firstrun") {
        browser.test.sendMessage("first run");
        location.hash = "#firstrun";
        browser.test.assertEq("#firstrun", location.hash);
        location.reload();
      } else {
        browser.test.notifyPass("second run");
      }
    }'''))

        extension.startup()
        extension.await_message('first run')
        extension.await_finish('second run')

        extension.unload()
