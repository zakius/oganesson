"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_generate.html.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''function background() {
  browser.test.log("running background script");

  browser.test.onMessage.addListener((x, y) => {
    browser.test.assertEq(x, 10, "x is 10");
    browser.test.assertEq(y, 20, "y is 20");

    browser.test.notifyPass("background test passed");
  });

  browser.test.sendMessage("running", 1);
}''')


class GenerateTest(FirefoxTest):
    def test_01_background(self):
        extension = self.load_extension(background=BACKGROUND)
        extension.startup()
        self.is_(extension.await_message('running'), 1, 'got correct value from extension')

        extension.send_message(10, 20)
        extension.await_finish()

        extension.unload()
