"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_downloads_resume.js.

The add-on's code is Firefox's, as it is. The download folder is the Downloads
folder of the browser's own temporary HOME, for Firefox's folder under the
temporary one, and it goes with the profile, for clearDownloads().

Where Firefox's server reads its Downloads module, this port reads the partial
file, "Unconfirmed <number>.crdownload" for Firefox's .part: the first response
ends once the file has the part of the data.

The test server speaks HTTP/1.0, whose Last-Modified Chromium doesn't trust to
tell a changed file. It then asks again for up to 1 KB before the end of the
partial file, to compare, so the Range header may start before the file's size
here, where Firefox's starts at it.

Both responses have X-Content-Type-Options: nosniff. Without it, Chromium waits
for more of the text to tell its type, and gets no partial file. The second's
Content-Range has the unit "bytes", which HTTP requires and Firefox's test server
leaves out: Chromium refuses a 206 response without it."""

import re
from pathlib import Path

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

TEST_DATA = b'This is 31 bytes of sample data'
TOTAL_LEN = 31
PARTIAL_LEN = 15

BACKGROUND = JS(r'''function backgroundScript() {
  let dlid = 0;
  let expectedState;
  browser.test.onMessage.addListener(async msg => {
    try {
      if (msg.resume) {
        expectedState = "complete";
        await browser.downloads.resume(dlid);
      } else {
        expectedState = "interrupted";
        dlid = await browser.downloads.download({ url: msg.url });
      }
    } catch (err) {
      browser.test.fail(`Unexpected error in test.onMessage: ${err}`);
    }
  });
  browser.downloads.onChanged.addListener(({ id, state }) => {
    if (dlid !== id || !state || state.current !== expectedState) {
      return;
    }

    browser.downloads.search({ id }).then(([download]) => {
      browser.test.sendMessage(expectedState, download);
    });
  });

  browser.test.sendMessage("ready");
}''')


class DownloadsResumeTest(FirefoxTest):
    prefs = {'download': {'prompt_for_download': False}}
    # The Range header of each request, None for none.
    ranges = []

    def file(headers):
        """Firefox's path handler: the first response ends after a part of the
        data, and a request with a Range header gets the rest."""
        test = DownloadsResumeTest
        test.ranges.append(headers.get('Range'))
        sent = {
            'Last-Modified': 'Thu, 1 Jan 2009 00:00:00 GMT',
            'Content-Type': 'text/plain',
            'X-Content-Type-Options': 'nosniff',
            'Accept-Ranges': 'bytes',
        }
        matches = re.fullmatch(r'bytes=(\d+)-', headers.get('Range') or '')
        if matches:
            start = int(matches[1])
            return (206, {**sent, 'Content-Range': f'bytes {start}-{TOTAL_LEN - 1}/{TOTAL_LEN}'},
                    TEST_DATA[start:])

        def part():
            yield TEST_DATA[:PARTIAL_LEN]
            folder = test.browser.home / 'Downloads'
            wait_for(lambda: [file for file in folder.glob('*.crdownload')
                              if file.stat().st_size == PARTIAL_LEN],
                     what='the partial file to be created')
        return 200, {**sent, 'Content-Length': str(TOTAL_LEN)}, part()

    routes = {'/file_download.txt': file}

    def check_item(self, item, **expected):
        """The checks of a download's fields; None is null or undefined, which
        Firefox's equal() takes as equal."""
        for field, value in expected.items():
            self.is_(item.get(field), value, f'download.{field} is correct')

    def test_01_setup(self):
        # The download folder and prefs are the class's.
        pass

    def test_02_resume_download_after_network_error(self):
        extension = self.load_extension(
            manifest={'permissions': ['downloads']}, background=BACKGROUND)
        extension.startup()
        extension.await_message('ready')

        extension.send_message({'url': self.server.url('/file_download.txt', host='localhost')})

        self.check_item(
            extension.await_message('interrupted'), error='NETWORK_FAILED', state='interrupted',
            paused=False, estimatedEndTime=None, canResume=True, bytesReceived=PARTIAL_LEN,
            totalBytes=TOTAL_LEN, exists=False)
        self.is_(self.ranges, [None], 'First request should expect a full response')

        extension.send_message({'resume': True})

        download = extension.await_message('complete')
        self.check_item(
            download, state='complete', paused=False, estimatedEndTime=None, canResume=False,
            error=None, bytesReceived=TOTAL_LEN, totalBytes=TOTAL_LEN, exists=True)
        self.is_(Path(download['filename']).read_bytes(), TEST_DATA,
                 'The resumed download has the full data')
        self.is_(len(self.ranges), 2, 'Second request should be a Range request')
        start = re.fullmatch(r'bytes=(\d+)-', self.ranges[1] or '')
        self.check(start and 0 < int(start[1]) <= PARTIAL_LEN, f'Range ok: {self.ranges[1]}')

        extension.unload()
