"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_chrome_ext_downloads_uniquify.html.

The add-on's code is Firefox's, as it is. The port answers the browser's own
save dialog, for Firefox's MockFilePicker, and takes the name it proposes. The
second file is "file_download (1).txt" here, for Firefox's
"file_download(1).txt"."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''function background() {
  const url = URL.createObjectURL(new Blob(["file content"]));
  browser.test.onMessage.addListener(async (filename, saveAs) => {
    try {
      let id = await browser.downloads.download({
        url,
        filename,
        saveAs,
        conflictAction: "uniquify",
      });
      browser.downloads.onChanged.addListener(delta => {
        if (delta.id == id && delta.state.current === "complete") {
          browser.test.sendMessage("done", {ok: true, id});
        }
      });
    } catch ({message}) {
      browser.test.sendMessage("done", {ok: false, message});
    }
  });
  browser.test.sendMessage("ready");
}''')


class DownloadsUniquifyTest(FirefoxTest):
    prefs = {'download': {'prompt_for_download': False}}

    def test_01_downloads_uniquify(self):
        folder = self.browser.home / 'Downloads'
        extension = self.load_extension(background=BACKGROUND,
                                        manifest={'permissions': ['downloads']})
        extension.startup()
        extension.await_message('ready')

        for save_as in (True, False):
            names = ('file_download.txt', 'file_download (1).txt')
            for name in names:
                extension.send_message('file_download.txt', save_as)
                if save_as:
                    self.browser.answer_save_dialog()
                self.assertEqual(extension.await_message('done').get('ok'), True,
                                 f'downloads.download() works with saveAs={save_as}')
                self.assertEqual((folder / name).stat().st_size, 12,
                                 'downloaded file is the correct size')
            for name in names:
                (folder / name).unlink()

        extension.unload()
