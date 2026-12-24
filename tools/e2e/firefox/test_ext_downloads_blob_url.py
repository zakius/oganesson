"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_downloads_blob_url.js.

The add-on's code is Firefox's, as it is. The browser's own save dialog, which
the port leaves open until the event page's idle time is long over, stands for
Firefox's MockFilePicker. A download of a blob: URL has no file name in it, so
the dialog's own proposal names the file. Left out: Gecko's telemetry of the
postponed idle timeout."""

import time

from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest
from harness import wait_for

BACKGROUND = JS(r'''async function background() {
  const blobUrl = URL.createObjectURL(new Blob(["1234567890123"]));
  browser.test.log(`Calling downloads.download with URL ${blobUrl}`);
  await browser.downloads.download({ url: blobUrl, saveAs: true });
  // TODO bug 2005952: if we revoke the URL immediately after
  // downloads.download() resolves, the download may fail if that is
  // processed before the blob:-URL is downloaded by the internals.
  // Test intermittently fails with --setenv=MOZ_CHAOSMODE=0xfb or
  // --verify.
  // TODO bug 2005952: uncomment upon fixing bug 2005952.
  // URL.revokeObjectURL(blobUrl);
  browser.test.sendMessage("download_done");
}''')


class DownloadsBlobUrlTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)

    def test_01_download_blob_with_slow_file_picker(self):
        extension = self.load_extension(
            manifest={'manifest_version': 3, 'permissions': ['downloads']},
            background=BACKGROUND)
        extension.startup()

        # Past the background's idle time, 10 seconds and 5 until it stops.
        time.sleep(20)
        self.browser.answer_save_dialog()

        downloads = self.browser.home / 'Downloads'
        wait_for(lambda: [path.read_text() for path in downloads.iterdir()] == ['1234567890123'],
                 what='the blob in the chosen file')

        extension.await_message('download_done')
        extension.unload()
