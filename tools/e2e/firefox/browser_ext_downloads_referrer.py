"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_downloads_referrer.js.

The add-on's code is Firefox's, as it is. "Save link as..." opens the browser's
own save dialog, which the port answers, for Firefox's MockFilePicker."""

from extension_test_utils import JS
from firefox import head

PATH = '/browser/toolkit/components/extensions/test/browser/data'

BACKGROUND = JS(r'''async function background() {
  browser.downloads.onCreated.addListener(async downloadInfo => {
    browser.test.sendMessage("download-on-created", downloadInfo);
  });
  browser.downloads.onChanged.addListener(async downloadInfo => {
    // Wait download to be completed.
    if (downloadInfo.state?.current !== "complete") {
      return;
    }
    browser.test.sendMessage("download-completed");
  });

  // Call an API method implemented in the parent process to make sure
  // registering the downloas.onCreated event listener has been completed.
  await browser.runtime.getBrowserInfo();

  browser.test.sendMessage("bg-page:ready");
}''')


class DownloadsReferrerTest(head.HttpsTest):
    https_routes = {
        f'{PATH}/test_downloads_referrer.html': (200, {'Content-Type': 'text/html'}, b'''<!DOCTYPE html>
<html>
  <head>
    <meta charset="utf-8">
    <title>Test downloads referrer</title>
  </head>
  <body>
    <a href="test-download.txt" class="test-link">test link</a>
  </body>
</html>
'''),
        f'{PATH}/test-download.txt':
            (200, {'Content-Type': 'text/plain'}, b'test download content\n'),
    }

    def test_01_download_item_referrer_info(self):
        test_url = f'https://example.com{PATH}/test_downloads_referrer.html'
        extension = self.load_extension(manifest={'permissions': ['downloads']},
                                        background=BACKGROUND)
        extension.startup()
        extension.await_message('bg-page:ready')

        page = self.open_tab(test_url)
        menu = head.open_context_menu(self, page, 'a.test-link')
        save, = [item for item in menu.items
                 if head.label_of(item).lower().startswith('save link as')]
        self.browser.click_view(save)
        self.browser.answer_save_dialog()
        info = extension.await_message('download-on-created')
        self.assertEqual(info['url'], f'https://example.com{PATH}/test-download.txt',
                         'Got the expected download url')
        self.assertEqual(info['referrer'], test_url, 'Got the expected referrer')

        # Wait for the download to have been completed.
        extension.await_message('download-completed')
        self.browser.close_target(page)
        extension.unload()
