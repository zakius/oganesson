"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_downloads_misc.js.

The add-on's code is Firefox's, as it is. Firefox runs its tasks on one
add-on, which its setup task loads; here each test loads its own and erases
its downloads at the end, so that the events a failed test didn't wait for
don't fail the next ones. The setup's download folder is the Downloads folder
of the browser's own temporary HOME (the class's prefs).

Where Firefox's test reads its Downloads module, this port uses the add-on:
waitForProgress() polls downloads.search() for bytesReceived, after the
download started, and clearDownloads() is downloads.erase(). The partial file
is this browser's, "Unconfirmed <number>.crdownload" for an .html file, for
Firefox's <name>.part. A route of the test server
doesn't see the query, so the download that streams has a path of its own
(stream.html) for Firefox's "&stream=1". The icons of getFileIcon() load in the
add-on's background page, for Firefox's windowless browser.

The server's stalled responses have X-Content-Type-Options: nosniff. Without
it, Chromium waits for more of the text to tell its type, and the download
shows no bytes and has no partial file yet. The Content-Range of a resumed
download has the unit "bytes", which HTTP requires and Firefox's test server
leaves out: Chromium refuses a 206 response without it.

Left out: the console's NotAllowedError in
test_file_removeFile_permission_failure, the text of a Gecko exception, and
Windows' way to make a file undeletable there."""

import json
import re
import threading
import time

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

TXT_FILE = 'file_download.txt'
# Firefox's data/file_download.txt.
TXT_DATA = b'This is a sample file used in download tests.\n'

TEST_DATA = b'This is 31 bytes of sample data'
INT_TOTAL_LEN = len(TEST_DATA)
INT_PARTIAL_LEN = 15

BACKGROUND = JS(r'''function backgroundScript() {
  let events = new Set();
  let eventWaiter = null;

  browser.downloads.onCreated.addListener(data => {
    events.add({ type: "onCreated", data });
    if (eventWaiter) {
      eventWaiter();
    }
  });

  browser.downloads.onChanged.addListener(data => {
    events.add({ type: "onChanged", data });
    if (eventWaiter) {
      eventWaiter();
    }
  });

  browser.downloads.onErased.addListener(data => {
    events.add({ type: "onErased", data });
    if (eventWaiter) {
      eventWaiter();
    }
  });

  // Returns a promise that will resolve when the given list of expected
  // events have all been seen.  By default, succeeds only if the exact list
  // of expected events is seen in the given order.  options.exact can be
  // set to false to allow other events and options.inorder can be set to
  // false to allow the events to arrive in any order.
  function waitForEvents(expected, options = {}) {
    function compare(a, b) {
      if (typeof b == "object" && b != null) {
        if (typeof a != "object") {
          return false;
        }
        return Object.keys(b).every(fld => compare(a[fld], b[fld]));
      }
      return a == b;
    }

    const exact = "exact" in options ? options.exact : true;
    const inorder = "inorder" in options ? options.inorder : true;
    return new Promise((resolve, reject) => {
      function check() {
        function fail(msg) {
          browser.test.fail(msg);
          reject(new Error(msg));
        }
        if (events.size < expected.length) {
          return;
        }
        if (exact && expected.length < events.size) {
          fail(
            `Got ${events.size} events but only expected ${expected.length}`
          );
          return;
        }

        let remaining = new Set(events);
        if (inorder) {
          for (let event of events) {
            if (compare(event, expected[0])) {
              expected.shift();
              remaining.delete(event);
            }
          }
        } else {
          expected = expected.filter(val => {
            for (let remainingEvent of remaining) {
              if (compare(remainingEvent, val)) {
                remaining.delete(remainingEvent);
                return false;
              }
            }
            return true;
          });
        }

        // Events that did occur have been removed from expected so if
        // expected is empty, we're done.  If we didn't see all the
        // expected events and we're not looking for an exact match,
        // then we just may not have seen the event yet, so return without
        // failing and check() will be called again when a new event arrives.
        if (!expected.length) {
          events = remaining;
          eventWaiter = null;
          resolve();
        } else if (exact) {
          fail(
            `Mismatched event: expecting ${JSON.stringify(
              expected[0]
            )} but got ${JSON.stringify(Array.from(remaining)[0])}`
          );
        }
      }
      eventWaiter = check;
      check();
    });
  }

  browser.test.onMessage.addListener(async (msg, ...args) => {
    let match = msg.match(/(\w+).request$/);
    if (!match) {
      return;
    }

    let what = match[1];
    if (what == "waitForEvents") {
      try {
        await waitForEvents(...args);
        browser.test.sendMessage("waitForEvents.done", { status: "success" });
      } catch (error) {
        browser.test.sendMessage("waitForEvents.done", {
          status: "error",
          errmsg: error.message,
        });
      }
    } else if (what == "clearEvents") {
      events = new Set();
      browser.test.sendMessage("clearEvents.done", { status: "success" });
    } else {
      try {
        let result = await browser.downloads[what](...args);
        browser.test.sendMessage(`${what}.done`, { status: "success", result });
      } catch (error) {
        browser.test.sendMessage(`${what}.done`, {
          status: "error",
          errmsg: error.message,
        });
      }
    }
  });

  browser.test.sendMessage("ready");
}''')

COMPLETE = {'previous': 'in_progress', 'current': 'complete'}


def paused_events(download_id):
    """Firefox's events for pause()."""
    return [
        {
            'type': 'onChanged',
            'data': {
                'id': download_id,
                'state': {'previous': 'in_progress', 'current': 'interrupted'},
                'paused': {'previous': False, 'current': True},
                'canResume': {'previous': False, 'current': True},
            },
        },
        {
            'type': 'onChanged',
            'data': {
                'id': download_id,
                'error': {'previous': None, 'current': 'USER_CANCELED'},
            },
        },
    ]


def resumed_events(download_id):
    """Firefox's events for resume(), and for the end of the download."""
    return [
        {
            'type': 'onChanged',
            'data': {
                'id': download_id,
                'state': {'previous': 'interrupted', 'current': 'in_progress'},
                'paused': {'previous': True, 'current': False},
                'canResume': {'previous': True, 'current': False},
                'error': {'previous': 'USER_CANCELED', 'current': None},
            },
        },
        {'type': 'onChanged', 'data': {'id': download_id, 'state': COMPLETE}},
    ]


class DownloadsMiscTest(FirefoxTest):
    prefs = {'download': {'prompt_for_download': False}}
    # Ends the responses that stall.
    finished = threading.Event()

    def interruptible(headers):
        """Firefox's handleRequest(): a simple GET stalls after a part of the
        data, and a resumed download (a GET with a Range header) completes."""
        text = {'Content-Type': 'text/plain', 'X-Content-Type-Options': 'nosniff'}
        if headers.get('Range'):
            start = end = None
            matches = re.match(r'^\s*bytes=(\d+)?-(\d+)?\s*$', headers['Range'])
            if matches:
                start = int(matches[1] or 0)
                end = int(matches[2] or INT_TOTAL_LEN - 1)
            if end is None or end >= INT_TOTAL_LEN:
                return 416, {**text, 'Content-Range': f'bytes */{INT_TOTAL_LEN}'}, b''
            return (206, {**text, 'Content-Range': f'bytes {start}-{end}/{INT_TOTAL_LEN}'},
                    TEST_DATA[start:end + 1])

        def stalled():
            yield TEST_DATA[:INT_PARTIAL_LEN]
            DownloadsMiscTest.finished.wait()
        return 200, {**text, 'Content-Length': str(INT_TOTAL_LEN)}, stalled()

    def stream(headers):
        def streamed():
            while not DownloadsMiscTest.finished.is_set():
                yield b'!' * 30
                time.sleep(0.05)
        return 200, {'Content-Type': 'text/plain', 'Content-Length': '10000'}, streamed()

    routes = {
        f'/data/{TXT_FILE}': (200, {'Content-Type': 'text/plain'}, TXT_DATA),
        '/interruptible/interruptible.html': interruptible,
        '/interruptible/pauseresume.html': interruptible,
        '/interruptible/remove-incomplete.html': interruptible,
        '/interruptible/stream.html': stream,
    }
    interruptible_count = 0

    @classmethod
    def tearDownClass(cls):
        cls.finished.set()
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        self.txt_url = self.server.url(f'/data/{TXT_FILE}', host='localhost')
        self.download_dir = self.browser.home / 'Downloads'
        self.extension = self.load_extension(
            manifest={'permissions': ['downloads']}, background=BACKGROUND)
        self.extension.startup()
        self.extension.await_message('ready')

    def tearDown(self):
        try:
            self.clear_downloads()
        finally:
            super().tearDown()

    def run_in_extension(self, what, *args):
        self.extension.send_message(f'{what}.request', *args)
        return self.extension.await_message(f'{what}.done')

    def clear_downloads(self):
        self.run_in_extension('erase', {})

    def get_interruptible_url(self, filename='interruptible.html'):
        count = type(self).interruptible_count
        type(self).interruptible_count += 1
        return self.server.url(f'/interruptible/{filename}?count={count}', host='localhost')

    def wait_for_progress(self, download_id, test):
        """waitForProgress(): the download's bytes, once `test` takes them."""
        def progress():
            found = self.run_in_extension('search', {'id': download_id}).get('result')
            return found and test(found[0]['bytesReceived']) and found[0]['bytesReceived']
        return wait_for(progress, timeout=30, interval=0.1, what='the download to progress')

    def wait_for_created_part_file(self):
        wait_for(lambda: list(self.download_dir.glob('*.crdownload')),
                 what='the partial file to be created')

    def download(self, options):
        """downloads.download(), which has to succeed: the download's ID."""
        msg = self.run_in_extension('download', options)
        self.is_(msg['status'], 'success', 'download() succeeded')
        return msg.get('result')

    def wait_for_events(self, message, *args):
        msg = self.run_in_extension('waitForEvents', *args)
        self.is_(msg['status'], 'success', f'{message} ({msg.get("errmsg")})')

    def start_interruptible(self, *filename):
        """Starts a download that stalls, and waits for its part of the
        data."""
        download_id = self.download({'url': self.get_interruptible_url(*filename)})
        self.wait_for_events('got created and changed events',
                             [{'type': 'onCreated', 'data': {'id': download_id}}])
        self.wait_for_progress(download_id, lambda count: count == INT_PARTIAL_LEN)
        return download_id

    def search_one(self, query):
        """downloads.search(), which has to find one download."""
        msg = self.run_in_extension('search', query)
        self.is_(msg['status'], 'success', 'search() succeeded')
        self.is_(len(msg['result']), 1, 'search() found 1 download')
        return msg['result'][0]

    def check_item(self, item, **expected):
        """The checks of a found download's fields; None is null or
        undefined, which Firefox's equal() takes as equal."""
        for field, value in expected.items():
            self.is_(item.get(field), value, f'download.{field} is correct')

    def check_error(self, what, *args, message):
        msg = self.run_in_extension(what, *args)
        self.is_(msg['status'], 'error', message)
        return msg.get('errmsg') or ''

    def check_success(self, what, *args, message=None):
        msg = self.run_in_extension(what, *args)
        self.is_(msg['status'], 'success',
                 f'{message or what + "() succeeded"} ({msg.get("errmsg")})')

    def check_found_by_error(self, download_id):
        msg = self.run_in_extension('search', {'error': 'USER_CANCELED'})
        self.is_(msg['status'], 'success', 'search() succeeded')
        found = [item for item in msg['result'] if item['id'] == download_id]
        self.is_(len(found), 1, 'search() by error found the paused download')

    def check_paused(self, download_id):
        self.check_item(
            self.search_one({'paused': True}), id=download_id, state='interrupted', paused=True,
            estimatedEndTime=None, canResume=True, error='USER_CANCELED',
            bytesReceived=INT_PARTIAL_LEN, totalBytes=INT_TOTAL_LEN, exists=False)
        self.check_found_by_error(download_id)

    def test_01_setup(self):
        # setUp() is Firefox's setup task.
        pass

    def test_02_events(self):
        download_id = self.download({'url': self.txt_url})
        self.wait_for_events('got onCreated and onChanged events', [
            {'type': 'onCreated', 'data': {'id': download_id, 'url': self.txt_url}},
            {'type': 'onChanged', 'data': {'id': download_id, 'state': COMPLETE}},
        ])

    def test_03_cancel(self):
        download_id = self.start_interruptible()
        self.check_success('cancel', download_id)

        # Firefox's TODO bug 1256243: This sequence of events is bogus
        self.wait_for_events('got onChanged events corresponding to cancel()', [
            {
                'type': 'onChanged',
                'data': {
                    'state': {'previous': 'in_progress', 'current': 'interrupted'},
                    'paused': {'previous': False, 'current': True},
                },
            },
            {
                'type': 'onChanged',
                'data': {
                    'id': download_id,
                    'error': {'previous': None, 'current': 'USER_CANCELED'},
                },
            },
            {
                'type': 'onChanged',
                'data': {
                    'id': download_id,
                    'paused': {'previous': True, 'current': False},
                },
            },
        ])

        self.check_item(
            self.search_one({'error': 'USER_CANCELED'}), id=download_id, state='interrupted',
            paused=False, estimatedEndTime=None, canResume=False, error='USER_CANCELED',
            totalBytes=INT_TOTAL_LEN, exists=False)

        self.check_error('pause', download_id, message='cannot pause a canceled download')
        self.check_error('resume', download_id, message='cannot resume a canceled download')

    def test_04_pauseresume(self):
        filename = 'pauseresume.html'
        download_id = self.start_interruptible(filename)
        self.wait_for_created_part_file()

        self.check_success('pause', download_id)
        self.wait_for_events('got onChanged event corresponding to pause',
                             paused_events(download_id))
        self.check_paused(download_id)

        self.check_error('pause', download_id, message='cannot pause an already paused download')

        self.check_success('resume', download_id)
        self.wait_for_events('got onChanged events for resume and complete',
                             resumed_events(download_id))

        self.check_item(
            self.search_one({'id': download_id}), state='complete', paused=False,
            estimatedEndTime=None, canResume=False, error=None, bytesReceived=INT_TOTAL_LEN,
            totalBytes=INT_TOTAL_LEN, exists=True)

        self.check_error('pause', download_id, message='cannot pause a completed download')
        self.check_error('resume', download_id, message='cannot resume a completed download')

    def test_05_pausecancel(self):
        download_id = self.start_interruptible()

        self.check_success('pause', download_id)
        self.wait_for_events('got onChanged event corresponding to pause',
                             paused_events(download_id))
        self.check_paused(download_id)

        self.check_success('cancel', download_id)
        self.wait_for_events('got onChanged event for cancel', [
            {
                'type': 'onChanged',
                'data': {
                    'id': download_id,
                    'paused': {'previous': True, 'current': False},
                    'canResume': {'previous': True, 'current': False},
                },
            },
        ])

        self.check_item(
            self.search_one({'id': download_id}), state='interrupted', paused=False,
            estimatedEndTime=None, canResume=False, error='USER_CANCELED',
            totalBytes=INT_TOTAL_LEN, exists=False)

    def test_06_pause_resume_cancel_badargs(self):
        bad_id = 1000
        for what in ('pause', 'resume', 'cancel'):
            errmsg = self.check_error(what, bad_id,
                                      message=f'{what}() failed with a bad download id')
            self.check('Invalid download id' in errmsg,
                       f'error message is descriptive: {errmsg}')

    def test_07_file_removal(self):
        download_id = self.download({'url': self.txt_url})
        self.wait_for_events('got onCreated and onChanged events', [
            {'type': 'onCreated', 'data': {'id': download_id, 'url': self.txt_url}},
            {'type': 'onChanged', 'data': {'id': download_id, 'state': COMPLETE}},
        ])

        self.check_success('removeFile', download_id)

        errmsg = self.check_error('removeFile', download_id, message='removeFile() fails since '
                                  'the file was already removed.')
        self.is_(errmsg,
                 f"Could not remove download id {download_id} because the file doesn't exist",
                 'removeFile() failed on removed file.')

        msg = self.run_in_extension('removeFile', 1000)
        self.is_(msg.get('errmsg'), 'Invalid download id 1000',
                 'removeFile() failed due to non-existent id')

    def test_08_file_removeFile_permission_failure(self):
        input_dirname = 'subdir_for_download'
        input_filename = 'downloaded_filename.txt'
        expected_dir = self.download_dir / input_dirname
        expected_path = expected_dir / input_filename

        download_id = self.download({
            'url': self.txt_url,
            'filename': f'{input_dirname}/{input_filename}',
        })
        self.wait_for_events('got onCreated and onChanged events', [
            {'type': 'onCreated', 'data': {'id': download_id, 'url': self.txt_url}},
            {'type': 'onChanged', 'data': {'id': download_id, 'state': COMPLETE}},
        ])

        self.check_item(self.search_one({'id': download_id}), filename=str(expected_path))

        # Temporarily make directory unreadable/inaccessible.
        expected_dir.chmod(0)
        try:
            errmsg = self.check_error('removeFile', download_id,
                                      message='removeFile() fails due to missing dir perms')
        finally:
            expected_dir.chmod(0o777)
        self.is_(errmsg, 'An unexpected error occurred', 'Error message redacted')

        self.check(expected_path.exists(), 'File exists before removeFile()')

        self.check_success('removeFile', download_id)
        self.is_(expected_path.exists(), False, 'File was really removed')

        # As a bonus: check that the re-created file can be deleted without issues.
        expected_path.write_text('content here')
        self.check_success('removeFile', download_id,
                           message='removeFile() succeeded after recreation')
        self.is_(expected_path.exists(), False, 'File was removed again')

    def test_09_removal_of_incomplete_download(self):
        filename = 'remove-incomplete.html'
        download_id = self.start_interruptible(filename)
        self.wait_for_created_part_file()

        self.check_success('pause', download_id)
        self.wait_for_events('got onChanged event corresponding to pause',
                             paused_events(download_id))

        errmsg = self.check_error('removeFile', download_id,
                                  message='removeFile() on paused download failed')
        self.check('Cannot remove incomplete download' in errmsg,
                   f'removeFile() failed due to download being incomplete: {errmsg}')

        self.check_success('resume', download_id)
        self.wait_for_events('got onChanged events for resume and complete',
                             resumed_events(download_id))

        self.check_success('removeFile', download_id, message='removeFile() succeeded '
                           'following completion of resumed download.')

    def test_10_erase(self):
        self.clear_downloads()
        self.run_in_extension('clearEvents')

        def download():
            download_id = self.download({'url': self.txt_url})
            self.wait_for_events('download finished', [
                {'type': 'onChanged',
                 'data': {'id': download_id, 'state': {'current': 'complete'}}},
            ], {'exact': False})
            return download_id

        def search(count):
            msg = self.run_in_extension('search', {})
            self.is_(msg['status'], 'success', 'search succeeded')
            self.is_(len(msg['result']), count, f'search found {count} downloads')

        dl1, dl2, dl3 = download(), download(), download()
        search(3)
        self.run_in_extension('clearEvents')

        self.check_success('erase', {'id': dl1}, message='erase by id succeeded')
        self.wait_for_events('received onErased event', [{'type': 'onErased', 'data': dl1}])
        search(2)

        self.check_success('erase', {}, message='erase everything succeeded')
        self.wait_for_events('received 2 onErased events', [
            {'type': 'onErased', 'data': dl2},
            {'type': 'onErased', 'data': dl3},
        ], {'inorder': False})
        search(0)

    def check_icon(self, size, *args, message):
        msg = self.run_in_extension('getFileIcon', *args)
        self.is_(msg['status'], 'success', f'getFileIcon() succeeded ({msg.get("errmsg")})')
        page = self.browser.extension_background(self.extension.id)
        try:
            loaded = page.eval('''new Promise(resolve => {
                const img = new Image();
                img.onload = () => resolve([img.height, img.width]);
                img.onerror = () => resolve(null);
                img.src = %s;
            })''' % json.dumps(msg.get('result')))
        finally:
            page.close()
        self.is_(loaded, [size, size], message)

    def test_11_getFileIcon(self):
        download_id = self.download({'url': self.txt_url})
        self.check_icon(32, download_id, message='returns an icon with the right size')

        self.wait_for_events('got events', [
            {'type': 'onCreated', 'data': {'id': download_id, 'url': self.txt_url}},
            {'type': 'onChanged'},
        ])
        self.check_icon(32, download_id,
                        message='returns an icon with the right size after download')

        errmsg = self.check_error('getFileIcon', download_id + 100,
                                  message='getFileIcon() failed')
        self.check('Invalid download id' in errmsg, f'download id is invalid: {errmsg}')

        for size in (127, 1):
            self.check_icon(size, download_id, {'size': size},
                            message='returns an icon with the right custom size')

        for size, message in (('foo', 'size is not a number'), (0, 'size is too small'),
                              (128, 'size is too big')):
            errmsg = self.check_error('getFileIcon', download_id, {'size': size},
                                      message=f'getFileIcon() fails: {message}')
            self.check('Error processing size' in errmsg, f'{message}: {errmsg}')

    def test_12_estimatedendtime(self):
        # Note we are not testing the actual value calculation of estimatedEndTime,
        # only whether it is null/non-null at the appropriate times.
        download_id = self.download({'url': self.get_interruptible_url('stream.html')})

        previous_bytes = self.wait_for_progress(download_id, lambda count: count > 0)
        self.wait_for_progress(download_id, lambda count: count > previous_bytes)

        item = self.search_one({'id': download_id})
        self.check(item.get('estimatedEndTime'), 'download.estimatedEndTime is correct')
        self.check(item['bytesReceived'] > 0, 'download.bytesReceived is correct')

        self.run_in_extension('cancel', download_id)

        item = self.search_one({'id': download_id})
        self.check(not item.get('estimatedEndTime'), 'download.estimatedEndTime is correct')

    def test_13_byExtension(self):
        download_id = self.download({'url': self.txt_url})
        self.check_item(self.search_one({'id': download_id}),
                        byExtensionName='Generated extension', byExtensionId=self.extension.id)
