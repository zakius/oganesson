"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_schema.js.

The add-on's code is Firefox's, as it is. The port leaves out the test's
switch that makes manifest warnings errors, and testUnknownProperties: this
browser warns of the unknown key and permission in Chromium's words."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''function background() {
  browser.test.assertEq(
    undefined,
    browser.manifest,
    "browser.manifest is not defined"
  );
  browser.test.assertTrue(
    !!browser.storage,
    "browser.storage should be defined"
  );
  browser.test.assertEq(
    undefined,
    browser.contextMenus,
    "browser.contextMenus should not be defined"
  );
  browser.test.notifyPass("schema");
}''')


class SchemaTest(FirefoxTest):
    def test_01_empty_schema(self):
        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'permissions': ['storage'],
            })
        extension.startup()
        extension.await_finish('schema')
        extension.unload()
