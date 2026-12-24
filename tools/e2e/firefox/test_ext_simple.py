"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_simple.js.

The add-ons' code is Firefox's, as it is. The port leaves out what only
Firefox's own code can see: whether an add-on is temporary, the test's switch
allowInsecureRequests, and the console's text for the refused key gecko_android
in applications. It also leaves out browser.extensionTypes, which this browser
doesn't have. Firefox's error for Manifest Version 1 is Chromium's here."""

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

    def test_02_manifest_unsupported_version(self):
        extension = self.load_extension(manifest={'manifest_version': 1})
        with self.assertRaises(RuntimeError, msg='manifest version 1 is rejected'):
            extension.startup()

    def test_03_manifest_V3_enabled(self):
        extension = self.load_extension(
            manifest={'manifest_version': 3},
            background=JS('''function() {
              browser.test.sendMessage("manifest", browser.runtime.getManifest());
            }'''))
        extension.startup()
        self.assertEqual(extension.await_message('manifest')['manifest_version'], 3,
                         'manifest V3 loads')
        extension.unload()

    def test_04_background(self):
        extension = self.load_extension(background=BACKGROUND, manifest=MANIFEST)
        extension.startup()
        self.assertEqual(extension.await_message('running'), 1,
                         'got correct value from extension')

        extension.send_message(10, 20)
        extension.await_finish()
        extension.unload()
