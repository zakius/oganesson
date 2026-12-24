"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_chrome_ext_downloads_saveAs.html.

The add-on's code is Firefox's, as it is. The port answers the browser's own
save dialog, which saves in the folder it opens at, for Firefox's
MockFilePicker: so a file in that folder shows the dialog's folder and the
name it proposed. Downloads go to the Downloads folder of the browser's own
temporary HOME. download.prompt_for_download stands for Firefox's pref
browser.download.useDownloadDir.

Left out is the last folder that the user picked, which this browser has for all
downloads and Firefox for each add-on and for private windows apart, and
Firefox's mode of private windows only."""

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

DOWNLOAD_FILENAME = 'file_download.nonext.txt'

BACKGROUND = JS(r'''function background() {
  const url = URL.createObjectURL(new Blob(["file content"]));
  browser.test.onMessage.addListener(async (filename, saveAs, isPrivate) => {
    try {
      let options = {
        url,
        filename,
        incognito: isPrivate,
      };
      // Only define the saveAs option if the argument was actually set
      if (saveAs !== undefined) {
        options.saveAs = saveAs;
      }
      let id = await browser.downloads.download(options);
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


class DownloadsSaveAsTest(FirefoxTest):
    prefs = {'download': {'prompt_for_download': False}}

    def set_prompt_for_download(self, prompt):
        page = self.open_tab('chrome://settings/downloads')
        wait_for(lambda: page.eval('!!chrome.settingsPrivate'), what='the settings page')
        page.eval('new Promise(done => chrome.settingsPrivate.setPref('
                  f"'download.prompt_for_download', {str(prompt).lower()}, '', done))")
        self.browser.close_target(page)

    def test_01_downloads_saveAs(self):
        folder = self.browser.home / 'Downloads'
        extension = self.load_extension(background=BACKGROUND, incognito_override='spanning',
                                        manifest={'permissions': ['downloads']})
        extension.startup()
        extension.await_message('ready')

        def download(filename, save_as, private):
            # As in Firefox's test, saveAs is undefined when it isn't given.
            extension.send_message(filename, *(() if save_as is None and not private
                                               else (save_as, private)))

        def check_file(filename):
            self.assertEqual(extension.await_message('done').get('ok'), True,
                             'downloads.download() works')
            self.assertEqual((folder / filename).stat().st_size, 12,
                             'downloaded file is the correct size')
            (folder / filename).unlink()

        def check_file_picker(save_as, private=False, filename=DOWNLOAD_FILENAME):
            download(filename, save_as, private)
            self.browser.answer_save_dialog()
            check_file(filename)

            # Test the user canceling the save dialog.
            download(filename, save_as, private)
            self.browser.answer_save_dialog('Escape')
            result = extension.await_message('done')
            self.assertFalse(result['ok'], 'download rejected if the user cancels the dialog')
            self.assertEqual(result['message'], 'Download canceled by the user',
                             'with the correct message')
            self.assertFalse((folder / filename).exists(), 'file was not downloaded')

        # saveAs=true uses the file picker as expected
        check_file_picker(True)
        # saveAs=true in PB
        check_file_picker(True, private=True)
        # saveAs=true when filename contains a path separator
        check_file_picker(True, filename=f'subdir/{DOWNLOAD_FILENAME}')

        # saveAs=false does not use the file picker
        download(DOWNLOAD_FILENAME, False, False)
        check_file(DOWNLOAD_FILENAME)

        # When saveAs is not set, the behavior should be determined by the
        # pref that normally determines whether the "Save As" prompt should be
        # displayed.
        self.set_prompt_for_download(True)
        check_file_picker(None)
        self.set_prompt_for_download(False)
        download(DOWNLOAD_FILENAME, None, False)
        check_file(DOWNLOAD_FILENAME)

        extension.unload()
