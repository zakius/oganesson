"""Ports of Firefox's test_ext_downloads_download.js and .html, in
toolkit/components/extensions/test/xpcshell/ and .../mochitest/, which have the
same name.

The add-ons' code is Firefox's, as it is, but for the .html file's background:
SpecialPowers, which tells it the platform, is gone, and a URL that isn't one
makes download() reject, where Firefox's throws. Downloads go to the Downloads
folder of the browser's own temporary HOME, and each file is checked and
removed once it is there. Each HTTP error has a path of its own, since a route
of the test server doesn't see the query.

What differs here, and is checked as it is: a second file of one name is
"file_download (1).txt", for Firefox's "file_download(1).txt"; spaces of a URL
stay in the file's name; and a private download asks where to save.

Left out:
- a file name with a dot and a space in it ("123. file"), which this browser
  takes;
- the names of a blob: URL's file without a `filename`, which is the blob's
  UUID here and "download" in Firefox;
- the Referer header, which Chromium's rule for request headers refuses;
- HTTP 402, whose error is SERVER_FAILED here and SERVER_UNAUTHORIZED in
  Firefox, and 407 from a server that isn't a proxy, which Chromium's network
  stack refuses;
- the checks for Windows."""

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

FILE_NAME = 'file_download.txt'
# Firefox's data/file_download.txt.
FILE_DATA = b'This is a sample file used in download tests.\n'
FILE_LEN = 46
ERROR_CONTENT = b'HTTP Error test'

BACKGROUND = JS(r'''function backgroundScript() {
  let blobUrl;
  browser.test.onMessage.addListener(async (msg, ...args) => {
    if (msg == "download.request") {
      let options = args[0];

      if (options.blobme) {
        let blob = new Blob(options.blobme);
        delete options.blobme;
        blobUrl = options.url = window.URL.createObjectURL(blob);
      }

      try {
        let id = await browser.downloads.download(options);
        browser.test.sendMessage("download.done", { status: "success", id });
      } catch (error) {
        browser.test.sendMessage("download.done", {
          status: "error",
          errmsg: error.message,
        });
      }
    } else if (msg == "killTheBlob") {
      window.URL.revokeObjectURL(blobUrl);
      blobUrl = null;
    }
  });

  browser.test.sendMessage("ready");
}''')

HTTP_ERRORS_BACKGROUND = JS(r'''function background() {
  let dlid = 0;
  let expectedState;
  browser.test.onMessage.addListener(async options => {
    try {
      expectedState = options.allowHttpErrors ? "complete" : "interrupted";
      dlid = await browser.downloads.download(options);
    } catch (err) {
      browser.test.fail(`Unexpected error in downloads.download(): ${err}`);
    }
  });
  function onChanged({ id, state }) {
    if (dlid !== id || !state || state.current === "in_progress") {
      return;
    }
    browser.test.assertEq(state.current, expectedState, "correct state");
    browser.downloads.search({ id }).then(([download]) => {
      browser.test.sendMessage("done", download.error);
    });
  }
  browser.downloads.onChanged.addListener(onChanged);
}''')

HTTP_DETAILS_BACKGROUND = JS(r'''function background() {
  browser.test.onMessage.addListener(async options => {
    try {
      await browser.downloads.download(options);
    } catch (err) {
      browser.test.sendMessage("done", { err: err.message });
    }
  });
  browser.downloads.onChanged.addListener(({ state }) => {
    if (state && state.current === "complete") {
      browser.test.sendMessage("done", { ok: true });
    }
  });
}''')

INVALID_PARAMETERS_BACKGROUND = JS(r'''async function background() {
  const url = "http://mochi.test:8888/tests/mobile/shared/components/extensions/test/mochitest/context_tabs_onUpdated_page.html";

  browser.test.assertThrows(
    () => browser.downloads.download(),
    /Incorrect argument types for downloads.download/,
    "Should fail without options"
  );

  await browser.test.assertRejects(
    browser.downloads.download({url: "invalid url"}),
    /invalid url is not a valid URL/,
    "Should fail on invalid URL"
  );

  browser.test.assertThrows(
    () => browser.downloads.download({}),
    /Property "url" is required/,
    "Should fail with no URL"
  );

  browser.test.assertThrows(
    () => browser.downloads.download({url, method: "DELETE"}),
    /Invalid enumeration value "DELETE"/,
    "Should fail with invalid method"
  );

  await browser.test.assertRejects(
    browser.downloads.download({url, headers: [{name: "Host", value: "Banana"}]}),
    /Forbidden request header name/,
    "Should fail with a forbidden header"
  );

  const absoluteFilename = "/tmp/file.gif";

  await browser.test.assertRejects(
    browser.downloads.download({url, filename: absoluteFilename}),
    /filename must not be an absolute path/,
    "Should fail with an absolute file path"
  );

  await browser.test.assertRejects(
    browser.downloads.download({url, filename: ""}),
    /filename must not be empty/,
    "Should fail with an empty file path"
  );

  await browser.test.assertRejects(
    browser.downloads.download({url, filename: "file."}),
    /filename must not contain illegal characters/,
    "Should fail with a dot in the filename"
  );

  await browser.test.assertRejects(
    browser.downloads.download({url, filename: "../file.gif"}),
    /filename must not contain back-references/,
    "Should fail with a file path that contains back-references"
  );

  browser.test.notifyPass("download.done");
}''')


class DownloadsDownloadTest(FirefoxTest):
    prefs = {'download': {'prompt_for_download': False}}
    # The headers of each request for /post-log.
    received = []

    def post_log(headers):
        DownloadsDownloadTest.received.append(headers)
        return 200, {'Set-Cookie': 'monster='}, b''

    routes = {
        f'/data/{FILE_NAME}': (200, {'Content-Type': 'text/plain'}, FILE_DATA),
        '/data/file%20%20%20download.txt': (200, {'Content-Type': 'text/plain'}, FILE_DATA),
        # Without a type of text, to whose files Chromium gives ".txt".
        '/dir/': (200, {'Content-Type': 'application/octet-stream'}, b'length=8'),
        '/post-log': post_log,
        **{f'/error/{code}': (code, {'Content-Type': 'text/plain'},
                              ERROR_CONTENT if code >= 400 else b'')
           for code in (204, 205, 404, 403, 504)},
    }

    def setUp(self):
        super().setUp()
        self.folder = self.browser.home / 'Downloads'

    def tearDown(self):
        leftover = [path.name for path in self.folder.iterdir()] if self.folder.exists() else []
        self.check(not leftover, f'Leftover files in the download directory: {leftover}')
        super().tearDown()

    def url(self, path):
        return self.server.url(path, host='localhost')

    def take_file(self, name, size, description):
        """Waits for the downloaded file, whole, and removes it."""
        path = self.folder / name
        wait_for(lambda: path.exists() and path.stat().st_size == size,
                 what=f'{name} with {size} bytes ({description})')
        path.unlink()

    def test_01_downloads(self):
        extension = self.load_extension(background=BACKGROUND,
                                        manifest={'permissions': ['downloads']},
                                        incognito_override='spanning')
        extension.startup()
        extension.await_message('ready')
        file_url = self.url(f'/data/{FILE_NAME}')

        def download(options):
            extension.send_message('download.request', options)
            return extension.await_message('download.done')

        def check_download(options, name, size, description):
            message = download(options)
            self.assertEqual(message['status'], 'success',
                             f'downloads.download() works with {description}: {message}')
            if options.get('incognito'):
                self.browser.answer_save_dialog()
            self.take_file(name, size, description)

        def check_error(options, error, description):
            message = download(options)
            self.is_(message['status'], 'error', f'downloads.download() fails with {description}')
            self.check(error in (message.get('errmsg') or ''),
                       f'error message for {description} is correct: {message}')

        # Call download() with just the url property.
        check_download({'url': file_url}, FILE_NAME, FILE_LEN, 'just source')
        # Call download() with a filename property, also with subdirs.
        for filename in ('newpath.txt', 'sub/dir/file', 'sub/dir/file2',
                         'sub/1. organized/file2', 'skip//part'):
            check_download({'url': file_url, 'filename': filename}, filename, FILE_LEN,
                           f'source and filename {filename}')
        for folder in ('sub/dir', 'sub/1. organized', 'sub', 'skip'):
            (self.folder / folder).rmdir()

        # Check conflictAction of "uniquify".
        (self.folder / FILE_NAME).touch()
        check_download({'url': file_url, 'conflictAction': 'uniquify'},
                       'file_download (1).txt', FILE_LEN, 'conflictAction=uniquify')
        (self.folder / FILE_NAME).unlink()

        # Check conflictAction of "overwrite".
        (self.folder / FILE_NAME).touch()
        check_download({'url': file_url, 'conflictAction': 'overwrite'}, FILE_NAME, FILE_LEN,
                       'conflictAction=overwrite')

        check_error({'url': 'this is not a valid URL'}, 'not a valid URL', 'invalid url')
        for filename, error in (
                ('', 'filename must not be empty'),
                ('/tmp/file_download.txt', 'filename must not be an absolute path'),
                ('../file_download.txt', 'filename must not contain back-references (..)'),
                ('foo/../../file_download.txt', 'filename must not contain back-references (..)'),
                ('like:this', 'filename must not contain illegal characters')):
            check_error({'url': file_url, 'filename': filename}, error, f'filename {filename!r}')

        # Try to download a blob url
        check_download({'blobme': ['Hello, world'], 'filename': FILE_NAME}, FILE_NAME,
                       len('Hello, world'), 'blob url')
        extension.send_message('killTheBlob')

        # Download a normal URL with an empty filename part.
        check_download({'url': self.url('/dir/')}, 'download', 8, 'normal url with empty filename')
        # Download a filename with multiple spaces, url is ignored for this test.
        check_download({'url': file_url, 'filename': 'a   file.txt'}, 'a   file.txt', FILE_LEN,
                       'filename with multiple spaces')
        # Download a normal URL with a leafname containing multiple spaces.
        check_download({'url': self.url('/data/file   download.txt')}, 'file   download.txt',
                       FILE_LEN, 'leafname with multiple spaces')

        # Check that the "incognito" property is supported.
        for incognito in (False, True):
            check_download({'url': file_url, 'incognito': incognito}, FILE_NAME, FILE_LEN,
                           f'incognito={incognito}')

        extension.unload()

    def check_http_errors(self, allow_http_errors):
        extension = self.load_extension(manifest={'permissions': ['downloads']},
                                        background=HTTP_ERRORS_BACKGROUND)
        extension.startup()
        for code, error in ((204, 'SERVER_BAD_CONTENT'),  # No Content
                            (205, 'SERVER_BAD_CONTENT'),  # Reset Content
                            (404, 'SERVER_BAD_CONTENT'),  # Not Found
                            (403, 'SERVER_FORBIDDEN'),  # Forbidden
                            (504, 'SERVER_FAILED')):  # Gateway Timeout
            extension.send_message({
                'url': self.url(f'/error/{code}'),
                'filename': f'test-{code}',
                'conflictAction': 'overwrite',
                'allowHttpErrors': allow_http_errors,
            })
            found = extension.await_message('done')
            if allow_http_errors:
                self.take_file(f'test-{code}', len(ERROR_CONTENT) if code >= 400 else 0,
                               f'HTTP {code}')
                self.check(not found, f'error must be ignored and hence false-y: {found}')
            else:
                self.is_(found, error, f'HTTP {code} must have the correct InterruptReason')
        extension.unload()

    def test_02_download_disallowed_http_errors(self):
        self.check_http_errors(False)

    def test_03_download_allowed_http_errors(self):
        self.check_http_errors(True)

    def test_04_download_http_details(self):
        extension = self.load_extension(manifest={'permissions': ['downloads']},
                                        background=HTTP_DETAILS_BACKGROUND,
                                        incognito_override='spanning')
        extension.startup()

        def download(**options):
            extension.send_message({**options, 'url': self.url('/post-log'),
                                    'conflictAction': 'overwrite'})
            if options.get('incognito'):
                self.browser.answer_save_dialog()
            result = extension.await_message('done')
            # A name of its own for each download would keep the save dialog
            # from asking about the last one's file. Chromium may add ".txt".
            for path in self.folder.glob('post-log*'):
                path.unlink()
            return result

        def check_request(posts, body=None, **headers):
            self.is_(len(self.server.posts), posts, 'method is correct')
            for name, value in headers.items():
                name = name.replace('_', '-')
                self.is_(self.received[-1].get(name), value, f'header {name} is correct')
            if body is not None:
                self.is_(self.server.posts[-1], body, 'body is correct')

        def check_error(error, **options):
            result = download(**options)
            self.check(error in (result.get('err') or ''), f'descriptive error message: {result}')

        # Test that site cookies are sent with download requests, and
        # "incognito" downloads use a separate cookie jar.
        for incognito in (False, True):
            self.check(download(incognito=incognito).get('ok'),
                       f'preflight to set cookies with incognito={incognito}')
            self.is_(self.received[-1].get('Cookie'), None, 'first request has no cookies')
            self.check(download(incognito=incognito).get('ok'),
                       f'download with cookie with incognito={incognito}')
            self.is_(self.received[-1].get('Cookie'), 'monster=',
                     'correct cookie header sent for second download')

        # Test method option.
        self.check(download().get('ok'), 'download works without the method option')
        check_request(posts=0)
        check_error('method: Invalid enumeration', method='PUT')
        self.check(download(method='POST').get('ok'), 'download works with POST method')
        check_request(posts=1)

        # Test body option values.
        check_error('body: Expected string', body=[])
        self.check(download(method='POST', body='of work').get('ok'),
                   'download works with POST method and body')
        check_request(posts=2, body=b'of work', Content_Length='7')

        # Test custom headers.
        check_error('"value" is required', headers=[{'name': 'X-Custom'}])
        self.check(download(headers=[{'name': 'X-Custom', 'value': '13'}]).get('ok'),
                   'download works with a custom header')
        check_request(posts=2, X_Custom='13')

        # Test forbidden headers.
        for name in ('DNT', 'Proxy-Connection', 'Sec-ret'):
            check_error('Forbidden request header', headers=[{'name': name, 'value': '1'}])

        extension.unload()

    def test_05_invalid_download_parameters(self):
        extension = self.load_extension(manifest={'permissions': ['downloads']},
                                        background=INVALID_PARAMETERS_BACKGROUND)
        extension.startup()
        extension.await_finish('download.done')
        extension.unload()
