"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_scripting_removeCSS.html.

The add-ons' code is Firefox's, as it is. The active tab is a page like
mochitest's runner (head_mochitest.py).
"""

from extension_test_utils import JS
from firefox.head_mochitest import MOCHITEST_HOST_PERMISSIONS, MochitestTest


class ScriptingRemoveCSSTest(MochitestTest):

    def make_extension(self, manifest=None, **other_props):
        return self.load_extension(
            manifest={
                'manifest_version': 3,
                'permissions': ['scripting'],
                'host_permissions': [*MOCHITEST_HOST_PERMISSIONS],
                'granted_host_permissions': True,
                **(manifest or {}),
            },
            **other_props)

    def test_01_removeCSS_with_invalid_tabId(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      // This tab ID should not exist.
      const tabId = 123456789;

      await browser.test.assertRejects(
        browser.scripting.removeCSS({
          target: { tabId },
          css: "* { background: rgb(42, 42, 42) }",
        }),
        `Invalid tab ID: ${tabId}`
      );

      browser.test.notifyPass("remove-css");
    }'''))

        extension.startup()
        extension.await_finish('remove-css')
        extension.unload()

    def test_02_removeCSS_without_insertCSS_called_before(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      const tabs = await browser.tabs.query({ active: true });
      browser.test.assertEq(1, tabs.length, "expected 1 tab");

      browser.scripting
        .removeCSS({
          target: { tabId: tabs[0].id },
          css: "* { background: rgb(42, 42, 42) }",
        })
        .then(() => {
          browser.test.notifyPass("remove-css");
        })
        .catch(() => {
          browser.test.notifyFail("remove-css");
        });
    }'''))

        extension.startup()
        extension.await_finish('remove-css')
        extension.unload()

    def test_03_removeCSS_with_origin_mismatch(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      const tabs = await browser.tabs.query({ active: true });
      browser.test.assertEq(1, tabs.length, "expected 1 tab");

      const cssColor = "rgb(42, 42, 42)";
      const cssParams = {
        target: { tabId: tabs[0].id },
        css: `* { background: ${cssColor} !important }`,
      };

      await browser.scripting.insertCSS({ ...cssParams, origin: "AUTHOR" });

      let results = await browser.scripting.executeScript({
        target: { tabId: tabs[0].id },
        func: () => {
          return window.getComputedStyle(document.body).backgroundColor;
        },
      });

      browser.test.assertEq(cssColor, results[0].result, "got expected color");

      // Here, we pass a different origin, which should result in no CSS
      // removal.
      await browser.scripting.removeCSS({ ...cssParams, origin: "USER" });

      browser.test.assertEq(
        cssColor,
        results[0].result,
        "got expected color after removeCSS"
      );

      browser.test.notifyPass("remove-css");
    }'''))

        extension.startup()
        extension.await_finish('remove-css')
        extension.unload()
