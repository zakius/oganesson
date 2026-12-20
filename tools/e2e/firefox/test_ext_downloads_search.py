"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_downloads_search.js.

The add-ons' code is Firefox's, as it is. The download folder is the Downloads
folder of the browser's own temporary HOME, for Firefox's folder under the
temporary one, so there are no earlier downloads to clear. A message to an
add-on is JSON here, so a query with a Date goes to the add-on's background page
as JavaScript.

Left out: the prefs of Firefox's download folder and timer precision."""

import datetime
import threading
import time

from extension_test_utils import JS, FirefoxTest

# Firefox's data/ folder.
TXT_FILE = 'file_download.txt'
TXT_DATA = b'This is a sample file used in download tests.\n'
TXT_LEN = 46
HTML_FILE = 'file_download.html'
HTML_DATA = b'''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
</head>
<body>

<div>Download HTML File</div>

</body>
</html>
'''
HTML_LEN = 117
EMPTY_FILE = 'empty_file_download.txt'
EMPTY_LEN = 0
BIG_LEN = 1000  # something bigger than both TXT_LEN and HTML_LEN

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

IN_PROGRESS_BACKGROUND = JS(r'''function background() {
  browser.test.onMessage.addListener(async (msg, url) => {
    let id = await browser.downloads.download({ url });
    let full = await browser.downloads.search({ id });

    browser.test.assertEq(
      full.length,
      1,
      "Found new download in search results"
    );
    browser.test.assertEq(
      full[0].totalBytes,
      -1,
      "New download still has totalBytes == -1"
    );

    browser.downloads.onChanged.addListener(info => {
      if (info.id == id && info.state && info.state.current == "complete") {
        browser.test.notifyPass("done");
      }
    });

    browser.test.sendMessage("started");
  });
}''')


def time_boundary():
    """timeBoundary(): a time, in milliseconds, that no download started in:
    after the previous one started and before the next one does."""
    def next_millisecond():
        now = time.time_ns() // 1_000_000
        while time.time_ns() // 1_000_000 == now:
            time.sleep(0.0001)
        return now
    next_millisecond()
    return next_millisecond()


def iso_string(milliseconds):
    """JavaScript's Date.toISOString()."""
    seconds, rest = divmod(milliseconds, 1000)
    moment = datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc)
    return f'{moment:%Y-%m-%dT%H:%M:%S}.{rest:03}Z'


class DownloadsSearchTest(FirefoxTest):
    prefs = {'download': {'prompt_for_download': False}}
    # Lets the server answer the download of test_02_inprogress.
    resume = threading.Event()

    def slow(headers):
        DownloadsSearchTest.resume.wait()
        return 200, {'Content-Type': 'text/plain'}, b''

    routes = {
        f'/data/{TXT_FILE}': (200, {'Content-Type': 'text/plain'}, TXT_DATA),
        f'/data/{HTML_FILE}': (200, {'Content-Type': 'text/html'}, HTML_DATA),
        f'/data/{EMPTY_FILE}': (200, {'Content-Type': 'text/plain'}, b''),
        '/data/slow': slow,
    }

    @classmethod
    def tearDownClass(cls):
        cls.resume.set()
        super().tearDownClass()

    def url(self, name):
        return self.server.url(f'/data/{name}', host='localhost')

    def download_path(self, name):
        return str(self.browser.home / 'Downloads' / name)

    def download(self, options):
        """downloads.download(), which has to succeed: the ID of the download,
        once it is complete."""
        self.extension.send_message('download.request', options)
        result = self.extension.await_message('download.done')
        self.is_(result['status'], 'success', f'download() succeeded ({result.get("errmsg")})')
        if result['status'] == 'success':
            self.extension.send_message('waitForComplete.request', result['id'])
            self.extension.await_message('waitForComplete.done')
        return result.get('id')

    def search(self, query):
        self.extension.send_message('search.request', query)
        return self.extension.await_message('search.done')

    def search_date(self, field, milliseconds):
        """search() with a Date."""
        page = self.browser.extension_background(self.extension.id)
        try:
            page.eval('__fxtestDeliver(["search.request", '
                      f'{{{field}: new Date({milliseconds})}}])', gesture=False)
        finally:
            page.close()
        return self.extension.await_message('search.done')

    def check_download_item(self, name, **expected):
        item = self.search({'id': self.download_ids[name]})
        self.is_(item['status'], 'success', 'search() succeeded')
        found = item.get('downloads') or []
        self.is_(len(found), 1, 'search() found exactly 1 download')
        for field, value in expected.items():
            self.is_(found[0].get(field) if found else None, value,
                     f'DownloadItem.{field} is correct')

    def check_found(self, item, expected, description, exact=False):
        """checkSearch()'s checks of search()'s result."""
        self.is_(item['status'], 'success',
                 f'search() for {description} succeeded ({item.get("errmsg")})')
        received = [found['id'] for found in item.get('downloads') or []]
        self.is_(len(received), len(expected),
                 f'search() for {description} found exactly {len(expected)} downloads')
        if exact:
            self.is_(received, [self.download_ids[name] for name in expected],
                     f'search() for {description} returned {expected} in this order')
            return
        for name, download_id in self.download_ids.items():
            includes = 'includes' if name in expected else 'does not include'
            self.is_(download_id in received, name in expected,
                     f'search() for {description} {includes} {name}')

    def check_search(self, query, expected, description, exact=False):
        self.check_found(self.search(query), expected, description, exact)

    def check_search_with_date(self, field, date, expected, description):
        self.check_found(self.search_date(field, date), expected, f'{description} as Date')
        self.check_search({field: date}, expected, f'{description} as numeric ms')
        self.check_search({field: str(date)}, expected, f'{description} as string ms')
        self.check_search({field: iso_string(date)}, expected, f'{description} as iso string')

    def check_bad_search(self, query, text, description):
        item = self.search(query)
        self.is_(item['status'], 'error', f'search() failed: {description}')
        message = item.get('errmsg') or ''
        self.check(text in message, f'error message for {description} was correct ({message}).')

    def test_01_search(self):
        self.extension = self.load_extension(
            manifest={'permissions': ['downloads']}, background=BACKGROUND)
        self.extension.startup()
        self.extension.await_message('ready')

        txt_url, html_url, empty_url = map(self.url, (TXT_FILE, HTML_FILE, EMPTY_FILE))
        txt_file2 = 'NewFile.txt'
        html_file2 = 'renamed.html'

        # Do some downloads...
        time1 = time_boundary()
        self.download_ids = {
            'txt1': self.download({'url': txt_url}),
            'txt2': self.download({'url': txt_url, 'filename': txt_file2}),
            'txt3': self.download({'url': empty_url}),
        }
        time2 = time_boundary()
        self.download_ids['html1'] = self.download({'url': html_url})
        self.download_ids['html2'] = self.download({'url': html_url, 'filename': html_file2})
        time3 = time_boundary()

        txts = ['txt1', 'txt2', 'txt3']
        htmls = ['html1', 'html2']

        # Search for each individual download and check the corresponding
        # DownloadItem.
        for name, url, file, mime, length in (
                ('txt1', txt_url, TXT_FILE, 'text/plain', TXT_LEN),
                ('txt2', txt_url, txt_file2, 'text/plain', TXT_LEN),
                ('txt3', empty_url, EMPTY_FILE, 'text/plain', EMPTY_LEN),
                ('html1', html_url, HTML_FILE, 'text/html', HTML_LEN),
                ('html2', html_url, html_file2, 'text/html', HTML_LEN)):
            self.check_download_item(
                name, url=url, filename=self.download_path(file), mime=mime, state='complete',
                bytesReceived=length, totalBytes=length, fileSize=length, exists=True)

        # Check that search with an invalid id returns nothing.
        self.check_search({'id': 1000}, [], 'invalid id')

        # Check url and urlRegex.
        html_regex = '[download]{8}.html+$'
        self.check_search({'url': txt_url}, ['txt1', 'txt2'], 'url')
        self.check_search({'urlRegex': html_regex}, htmls, 'url regexp')
        self.check_search({'url': html_url, 'urlRegex': html_regex}, htmls,
                          'compatible url+urlRegex')
        self.check_search({'url': txt_url, 'urlRegex': html_regex}, [],
                          'incompatible url+urlRegex')

        # Check filename and filenameRegex.
        self.check_search({'filename': self.download_path(TXT_FILE)}, ['txt1'], 'filename')
        self.check_search({'filenameRegex': html_regex}, ['html1'], 'filename regex')
        self.check_search(
            {'filename': self.download_path(HTML_FILE), 'filenameRegex': html_regex}, ['html1'],
            'compatible filename+filename regex')
        self.check_search(
            {'filename': self.download_path(TXT_FILE), 'filenameRegex': html_regex}, [],
            'incompatible filename+filename regex')

        # Check positive search terms, which are case-insensitive, and
        # negative ones. These include a "." as otherwise they could match a
        # part of the randomly named temporary directory the downloads are in.
        self.check_search({'query': ['file_download']}, txts + htmls, 'term file_download')
        self.check_search({'query': ['NewFile']}, ['txt2'], 'term NewFile')
        self.check_search({'query': ['nEwfILe']}, ['txt2'], 'term nEwfiLe')
        self.check_search({'query': ['-.txt']}, htmls, 'term -.txt')
        self.check_search({'query': ['.html', '-renamed']}, ['html1'],
                          'positive and negative terms')

        # Check startedBefore and startedAfter.
        self.check_search_with_date('startedBefore', time1, [], 'before time1')
        self.check_search_with_date('startedBefore', time2, txts, 'before time2')
        self.check_search_with_date('startedBefore', time3, txts + htmls, 'before time3')
        self.check_search_with_date('startedAfter', time1, txts + htmls, 'after time1')
        self.check_search_with_date('startedAfter', time2, htmls, 'after time2')
        self.check_search_with_date('startedAfter', time3, [], 'after time3')

        # Check simple search on totalBytes.
        self.check_search({'totalBytes': TXT_LEN}, ['txt1', 'txt2'], 'totalBytes')
        self.check_search({'totalBytes': HTML_LEN}, htmls, 'totalBytes')

        # Check simple test on totalBytes{Greater,Less}
        # (NB: TXT_LEN < HTML_LEN < BIG_LEN)
        self.check_search({'totalBytesGreater': 0}, ['txt1', 'txt2', *htmls],
                          'totalBytesGreater than 0')
        self.check_search({'totalBytesGreater': TXT_LEN}, htmls,
                          f'totalBytesGreater than {TXT_LEN}')
        self.check_search({'totalBytesGreater': HTML_LEN}, [],
                          f'totalBytesGreater than {HTML_LEN}')
        self.check_search({'totalBytesLess': TXT_LEN}, ['txt3'], f'totalBytesLess than {TXT_LEN}')
        self.check_search({'totalBytesLess': HTML_LEN}, txts, f'totalBytesLess than {HTML_LEN}')
        self.check_search({'totalBytesLess': BIG_LEN}, txts + htmls,
                          f'totalBytesLess than {BIG_LEN}')

        # Bug 1503760 check if 0 byte files with no search query are returned.
        self.check_search({}, txts + htmls, 'no query')

        # Check good combinations of totalBytes*.
        self.check_search({'totalBytes': HTML_LEN, 'totalBytesGreater': TXT_LEN}, htmls,
                          'totalBytes and totalBytesGreater')
        self.check_search({'totalBytes': TXT_LEN, 'totalBytesLess': HTML_LEN}, ['txt1', 'txt2'],
                          'totalBytes and totalBytesLess')
        self.check_search(
            {'totalBytes': HTML_LEN, 'totalBytesLess': BIG_LEN, 'totalBytesGreater': 0}, htmls,
            'totalBytes and totalBytesLess and totalBytesGreater')

        # Check bad combination of totalBytes*.
        self.check_search({'totalBytesLess': TXT_LEN, 'totalBytesGreater': HTML_LEN}, [],
                          'bad totalBytesLess, totalBytesGreater combination')
        self.check_search({'totalBytes': TXT_LEN, 'totalBytesGreater': HTML_LEN}, [],
                          'bad totalBytes, totalBytesGreater combination')
        self.check_search({'totalBytes': HTML_LEN, 'totalBytesLess': TXT_LEN}, [],
                          'bad totalBytes, totalBytesLess combination')

        # Check mime.
        self.check_search({'mime': 'text/plain'}, txts, 'mime text/plain')
        self.check_search({'mime': 'text/html'}, htmls, 'mime text/html')
        self.check_search({'mime': 'video/webm'}, [], 'mime video/webm')

        # Check fileSize.
        self.check_search({'fileSize': TXT_LEN}, ['txt1', 'txt2'], 'fileSize')
        self.check_search({'fileSize': HTML_LEN}, htmls, 'fileSize')

        # Check multiple query properties: as many fields as a single search
        # takes.
        self.check_search({
            'url': txt_url,
            'urlRegex': 'download',
            'filename': self.download_path(TXT_FILE),
            'filenameRegex': 'download',
            'query': ['download'],
            'startedAfter': str(time1),
            'startedBefore': str(time2),
            'totalBytes': TXT_LEN,
            'totalBytesGreater': 0,
            'totalBytesLess': BIG_LEN,
            'mime': 'text/plain',
            'fileSize': TXT_LEN,
        }, ['txt1'], 'many properties')

        # Check simple orderBy (forward and backward).
        self.check_search({'orderBy': ['startTime']}, txts + htmls, 'orderBy startTime',
                          exact=True)
        self.check_search({'orderBy': ['-startTime']}, ['html2', 'html1', 'txt3', 'txt2', 'txt1'],
                          'orderBy -startTime', exact=True)

        # Check orderBy with multiple fields.
        # NB: the txt and html URLs differ only in extension and .html
        # precedes .txt. The empty file's begins with e which precedes f.
        self.check_search({'orderBy': ['url', '-startTime']},
                          ['txt3', 'html2', 'html1', 'txt2', 'txt1'],
                          'orderBy with multiple fields', exact=True)

        # Check orderBy with limit.
        self.check_search({'orderBy': ['url'], 'limit': 1}, ['txt3'], 'orderBy with limit',
                          exact=True)

        # Check bad arguments.
        self.check_bad_search('myquery', 'Incorrect argument type', 'query is not an object')
        self.check_bad_search({'bogus': 'boo'}, 'Unexpected property',
                              'query contains an unknown field')
        self.check_bad_search({'query': 'query string'}, 'Expected array',
                              'query.query is a string')
        for field in ('startedBefore', 'startedAfter', 'endedBefore', 'endedAfter'):
            self.check_bad_search({field: 'i am not a time'}, 'Type error',
                                  f'query.{field} is not a valid time')
        self.check_bad_search({'urlRegex': '['}, 'Invalid urlRegex',
                              'query.urlRegexp is not a valid regular expression')
        self.check_bad_search({'filenameRegex': '['}, 'Invalid filenameRegex',
                              'query.filenameRegexp is not a valid regular expression')
        self.check_bad_search({'orderBy': 'startTime'}, 'Expected array',
                              'query.orderBy is not an array')
        self.check_bad_search({'orderBy': ['bogus']}, 'Invalid orderBy field',
                              'query.orderBy references a non-existent field')

        self.extension.unload()

    def test_02_inprogress(self):
        # Test that downloads with totalBytes of -1 (ie, that have not yet
        # started) work properly. See Firefox's bug 1519762.
        extension = self.load_extension(
            manifest={'permissions': ['downloads']}, background=IN_PROGRESS_BACKGROUND)
        extension.startup()
        extension.send_message('go', self.url('slow'))
        extension.await_message('started')
        self.resume.set()
        extension.await_finish('done')
        extension.unload()
        self.check('/data/slow' in self.server.requests, 'slow path was actually hit')
