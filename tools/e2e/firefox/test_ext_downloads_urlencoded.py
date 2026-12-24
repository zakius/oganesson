"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_downloads_urlencoded.js.

The add-on's code is Firefox's, as it is. Downloads go to the Downloads folder
of the browser's own temporary HOME. What differs: this browser keeps a "%" of
the URL in the file's name, where Firefox puts "_" (the third download)."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''function backgroundScript() {
  let complete = new Map();

  function waitForComplete(id) {
    if (complete.has(id)) {
      return complete.get(id).promise;
    }

    let promise = new Promise(resolve => {
      complete.set(id, { resolve });
    });
    complete.get(id).promise = promise;
    return promise;
  }

  browser.downloads.onChanged.addListener(change => {
    if (change.state && change.state.current == "complete") {
      // Make sure we have a promise.
      waitForComplete(change.id);
      complete.get(change.id).resolve();
    }
  });

  browser.test.onMessage.addListener(async (msg, ...args) => {
    if (msg == "download.request") {
      try {
        let id = await browser.downloads.download(args[0]);
        browser.test.sendMessage("download.done", { status: "success", id });
      } catch (error) {
        browser.test.log(`downloads.download failed: ${error}`);
        browser.test.sendMessage("download.done", {
          status: "error",
          errmsg: error.message,
        });
      }
    } else if (msg == "search.request") {
      try {
        let downloads = await browser.downloads.search(args[0]);
        browser.test.sendMessage("search.done", {
          status: "success",
          downloads,
        });
      } catch (error) {
        browser.test.log(`downloads.search failed: ${error}`);
        browser.test.sendMessage("search.done", {
          status: "error",
          errmsg: error.message,
        });
      }
    } else if (msg == "waitForComplete.request") {
      await waitForComplete(args[0]);
      browser.test.sendMessage("waitForComplete.done");
    }
  });

  browser.test.sendMessage("ready");
}''')

# The path's last part, download()'s file name, and the name of the file.
FILES = [
    ('file%2Fencode.txt', None, 'file_encode.txt'),
    ('file%F0%9F%9A%B2encoded.txt', None, 'file\U0001F6B2encoded.txt'),
    ('file%X%20encode.txt', None, 'file%X encode.txt'),
    ('file%E3%80%82encode.txt', None, 'file\u3002encode.txt'),
    ('ignored-because-filename-param.txt', 'file%%percent%2.txt', 'file__percent_2.txt'),
]
CONTENT = b'length=8'


class DownloadsUrlencodedTest(FirefoxTest):
    prefs = {'download': {'prompt_for_download': False}}
    routes = {f'/data/{name}': (200, {'Content-Type': 'text/plain'}, CONTENT)
              for name, _, _ in FILES}

    def test_01_decoded_filename_download(self):
        extension = self.load_extension(background=BACKGROUND,
                                        manifest={'permissions': ['downloads']})

        def search(query):
            extension.send_message('search.request', query)
            found = extension.await_message('search.done')
            self.assertEqual(found['status'], 'success', 'search() succeeded')
            return found['downloads']

        extension.startup()
        extension.await_message('ready')

        folder = self.browser.home / 'Downloads'
        ids = []
        for name, filename, _ in FILES:
            options = {'url': self.server.url(f'/data/{name}', host='localhost')}
            if filename:
                options['filename'] = filename
            extension.send_message('download.request', options)
            result = extension.await_message('download.done')
            self.assertEqual(result['status'], 'success', 'download() succeeded')
            extension.send_message('waitForComplete.request', result['id'])
            extension.await_message('waitForComplete.done')
            ids.append(result['id'])

        for download_id, (name, _, decoded) in zip(ids, FILES):
            items = search({'id': download_id})
            self.assertEqual(len(items), 1, 'search() found exactly 1 download')
            expected = {
                'url': self.server.url(f'/data/{name}', host='localhost'),
                'filename': str(folder / decoded),
                'state': 'complete',
                'bytesReceived': len(CONTENT),
                'totalBytes': len(CONTENT),
                'fileSize': len(CONTENT),
                'exists': True,
            }
            for field, value in expected.items():
                self.is_(items[0].get(field), value, f'DownloadItem.{field} is correct')

        # Searching for downloads by the decoded filename works correctly.
        for download_id, (_, _, decoded) in zip(ids, FILES):
            self.is_([item['id'] for item in search({'filename': str(folder / decoded)})],
                     [download_id], f'search() for {decoded} found its download')

        extension.unload()
