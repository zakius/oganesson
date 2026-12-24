"""Port of Firefox's toolkit/components/extensions/test/mochitest/
test_ext_storage_manager_capabilities.html.

The add-ons' code is Firefox's, as it is. Its prefs, which answer Gecko's
prompt for persistent storage, are left out: no check asks for it."""

from extension_test_utils import JS
from firefox.head_mochitest import DIR, MochitestTest

BACKGROUND = JS(r'''function background() {
  browser.test.assertTrue(navigator.storage !== undefined, "Has storage api interface");

  // Test estimate.
  browser.test.assertTrue("estimate" in navigator.storage, "Has estimate function");
  browser.test.assertEq("function", typeof navigator.storage.estimate, "estimate is function");
  browser.test.assertTrue(navigator.storage.estimate() instanceof Promise, "estimate returns a promise");

  return browser.test.notifyPass("navigation_storage_api.done");
}''')

CONTENT_SCRIPT = JS(r'''function contentScript() {
  // Should not access storage api in non-secure context.
  browser.test.assertEq(undefined, navigator.storage,
                        "A page from the unsecure http protocol " +
                        "doesn't have access to the navigator.storage API");

  return browser.test.notifyPass("navigation_storage_api.done");
}''')

SECURE_CONTENT_SCRIPT = JS(r'''function contentScript() {
  browser.test.assertTrue(navigator.storage !== undefined, "Has storage api interface");

  // Test estimate.
  browser.test.assertTrue("estimate" in navigator.storage, "Has estimate function");
  browser.test.assertEq("function", typeof navigator.storage.estimate, "estimate is function");

  // The promise that estimate function returns belongs to the content page,
  // but the Promise constructor belongs to the content script sandbox.
  // Check window.Promise here.
  browser.test.assertTrue(navigator.storage.estimate() instanceof window.Promise, "estimate returns a promise");

  return browser.test.notifyPass("navigation_storage_api.done");
}''')


class StorageManagerCapabilitiesTest(MochitestTest):
    def check_content_script(self, scheme, script):
        extension = self.load_extension(
            manifest={
                'content_scripts': [{
                    'matches': [f'{scheme}://example.com/*/file_sample.html'],
                    'js': ['content_script.js'],
                }],
            },
            files={'content_script.js': script})
        extension.startup()
        page = self.open_tab(f'{scheme}://example.com{DIR}/file_sample.html')
        extension.await_finish('navigation_storage_api.done')
        extension.unload()
        self.browser.close_target(page)

    def test_01_background_script(self):
        extension = self.load_extension(background=BACKGROUND)
        extension.startup()
        extension.await_finish('navigation_storage_api.done')
        extension.unload()

    def test_02_content_script(self):
        self.check_content_script('http', CONTENT_SCRIPT)

    def test_03_content_script_secure(self):
        self.check_content_script('https', SECURE_CONTENT_SCRIPT)
