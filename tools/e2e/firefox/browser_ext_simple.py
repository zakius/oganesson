"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_simple.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND_SCRIPT = JS(r'''function backgroundScript() {
  browser.test.log("running background script");

  browser.test.onMessage.addListener((x, y) => {
    browser.test.assertEq(x, 10, "x is 10");
    browser.test.assertEq(y, 20, "y is 20");

    browser.test.notifyPass("background test passed");
  });

  browser.test.sendMessage("running", 1);
}''')

MANIFEST = {
    'name': 'Simple extension test',
    'version': '1.0',
    'manifest_version': 2,
    'description': '',
}


class SimpleTest(FirefoxTest):
    def test_01_simple(self):
        extension = self.load_extension(manifest=MANIFEST)
        extension.startup()
        extension.unload()

    def test_02_background(self):
        extension = self.load_extension(background=BACKGROUND_SCRIPT, manifest=MANIFEST)
        extension.startup()
        self.is_(extension.await_message('running'), 1, 'got correct value from extension')

        extension.send_message(10, 20)
        extension.await_finish()

        extension.unload()
