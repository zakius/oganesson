"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_downloads.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''function backgroundScript() {
  browser.test.assertTrue(!!browser.downloads, "`downloads` API is present.");
  browser.test.assertTrue(
    !!browser.downloads.FilenameConflictAction,
    "`downloads.FilenameConflictAction` enum is present."
  );
  browser.test.assertTrue(
    !!browser.downloads.InterruptReason,
    "`downloads.InterruptReason` enum is present."
  );
  browser.test.assertTrue(
    !!browser.downloads.DangerType,
    "`downloads.DangerType` enum is present."
  );
  browser.test.assertTrue(
    !!browser.downloads.State,
    "`downloads.State` enum is present."
  );
  browser.test.notifyPass("downloads tests");
}''')


class DownloadsTest(FirefoxTest):
    def test_01_downloads_api_namespace_and_permissions(self):
        extension = self.load_extension(
            background=BACKGROUND,
            manifest={'permissions': ['downloads', 'downloads.open']})
        extension.startup()
        extension.await_finish('downloads tests')
        extension.unload()
