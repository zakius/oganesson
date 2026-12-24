"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_downloads_cookieStoreId.js.

The add-ons' code is Firefox's, but for one thing: a message to an add-on is
JSON here, which has no RegExp, so `exceptionRe` comes as its source and the
add-on makes the RegExp. firefox-container-1 is Personal here, as in Firefox.
Chromium always asks where to save a private download, so the port answers its
save dialog, and it holds back a file without a known extension from a plain
HTTP server, so the test's host counts as secure
(--unsafely-treat-insecure-origin-as-secure).

Firefox's setup task makes a download folder of its own and points its download
prefs at it; here downloads go to the Downloads folder of the browser's own
temporary HOME, without asking where (the class's prefs). Its pref
privacy.userContext.enabled, which turns Firefox's containers on, has no equal:
this browser's containers are always on. The cookies go with the profile, for
Services.cookies.removeAll()."""

import urllib.parse

from extension_test_utils import JS, FirefoxTest

DOWNLOAD_URL = 'http://example.net/download'


def cookies_to_mime(cookies):
    # `safe` is what encodeURIComponent() keeps, too.
    return 'dummy/' + urllib.parse.quote(cookies, safe="!~*'()").lower()


def mime_to_cookies(mime):
    return urllib.parse.unquote(mime.replace('dummy/', ''))


def mirror_cookies(headers):
    # Assign the result through the MIME-type, to make it easier to read the
    # result via the downloads API. Response of length 7.
    return 200, {'Content-Type': cookies_to_mime(headers.get('Cookie', ''))}, b'1234567'


SET_COOKIES = JS(r'''async function background() {
      let url = "http://example.net/download";
      // Add default cookie
      await browser.cookies.set({
        url,
        name: "cookie_normal",
        value: "1",
      });

      // Add private cookie
      await browser.cookies.set({
        url,
        storeId: "firefox-private",
        name: "cookie_private",
        value: "1",
      });

      // Add container cookie
      await browser.cookies.set({
        url,
        storeId: "firefox-container-1",
        name: "cookie_container",
        value: "1",
      });
      browser.test.sendMessage("cookies set");
    }''')

DOWNLOADS = JS(r'''function background() {
      browser.test.onMessage.addListener(async (method, data) => {
        async function getDownload(data) {
          let donePromise = new Promise(resolve => {
            browser.downloads.onChanged.addListener(async delta => {
              if (delta.state?.current === "complete") {
                resolve(delta.id);
              }
            });
          });
          let downloadId = await browser.downloads.download(data);
          browser.test.assertEq(await donePromise, downloadId, "got download");
          let [download] = await browser.downloads.search({ id: downloadId });
          browser.test.log(`Download results: ${JSON.stringify(download)}`);
          // Delete the file since we aren't interested in it.
          // TODO bug 1654819: On Windows the file may be recreated.
          await browser.downloads.removeFile(download.id);
          // Sanity check to verify that we got the result from /download.
          browser.test.assertEq(7, download.fileSize, "download succeeded");
          return download;
        }
        function checkDownloadError(data) {
          return browser.test.assertRejects(
            browser.downloads.download(data.downloadData),
            new RegExp(data.exceptionRe)
          );
        }
        function search(data) {
          return browser.downloads.search(data);
        }
        function erase(data) {
          return browser.downloads.erase(data);
        }
        switch (method) {
          case "getDownload":
            return browser.test.sendMessage(method, await getDownload(data));
          case "checkDownloadError":
            return browser.test.sendMessage(
              method,
              await checkDownloadError(data)
            );
          case "search":
            return browser.test.sendMessage(method, await search(data));
          case "erase":
            return browser.test.sendMessage(method, await erase(data));
        }
      });
    }''')


class DownloadsCookieStoreIdTest(FirefoxTest):
    hosts = ('example.net',)
    routes = {'/download': mirror_cookies}
    prefs = {'download': {'prompt_for_download': False}}
    browser_args = (*FirefoxTest.browser_args,
                    '--unsafely-treat-insecure-origin-as-secure=http://example.net')

    def set_up_cookies(self):
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={'permissions': ['cookies', 'http://example.net/download']},
            background=SET_COOKIES)
        extension.startup()
        extension.await_message('cookies set')
        extension.unload()

    def create_download_test_extension(self, extra_permissions=(), incognito=False):
        return self.load_extension(
            incognito_override='spanning' if incognito else None,
            manifest={'permissions': ['downloads', *extra_permissions]},
            background=DOWNLOADS)

    def get_result(self, extension, method, data):
        extension.send_message(method, data)
        if method == 'getDownload' and data.get('incognito'):
            self.browser.answer_save_dialog()
        return extension.await_message(method)

    def get_cookies(self, extension, **data):
        download = self.get_result(extension, 'getDownload', {'url': DOWNLOAD_URL, **data})
        # The "/download" endpoint mirrors received cookies via Content-Type.
        return mime_to_cookies(download['mime'])

    def check_download_error(self, extension, exception_re, **data):
        self.get_result(extension, 'checkDownloadError', {
            'exceptionRe': exception_re, 'downloadData': {'url': DOWNLOAD_URL, **data}})

    def check_search(self, extension, query, length, message, cookies=None):
        """downloads.search(query) finds `length` downloads, the first one
        with `cookies`."""
        found = self.get_result(extension, 'search', query)
        self.is_(len(found), length, f'{message} results length')
        if cookies is not None:
            self.is_(mime_to_cookies(found[0]['mime']) if found else None, cookies,
                     f'{message} cookies')

    def run_tests(self, extension, container_download_allowed, private_allowed):
        no_permission = 'No permission for cookieStoreId'
        forced_incognito_exception = None
        if not private_allowed:
            forced_incognito_exception = 'private browsing access not allowed'
        elif not container_download_allowed:
            forced_incognito_exception = no_permission

        # Test default container download
        if container_download_allowed:
            self.is_(self.get_cookies(extension, cookieStoreId='firefox-default'),
                     'cookie_normal=1', 'Default container cookies for downloads.download')
        else:
            self.check_download_error(extension, no_permission, cookieStoreId='firefox-default')

        # Test private container download
        if private_allowed and container_download_allowed:
            self.is_(self.get_cookies(extension, cookieStoreId='firefox-private', incognito=True),
                     'cookie_private=1', 'Private container cookies for downloads.download')
        else:
            self.check_download_error(extension, forced_incognito_exception,
                                      cookieStoreId='firefox-private', incognito=True)

        # Test firefox-container-1 download
        if container_download_allowed:
            self.is_(self.get_cookies(extension, cookieStoreId='firefox-container-1'),
                     'cookie_container=1', 'firefox-container-1 cookies for downloads.download')
        else:
            self.check_download_error(extension, no_permission,
                                      cookieStoreId='firefox-container-1')

        # Test mismatched incognito and cookieStoreId download
        self.check_download_error(
            extension,
            forced_incognito_exception
            or 'Illegal to set non-private cookieStoreId in a private window',
            incognito=True, cookieStoreId='firefox-container-1')
        self.check_download_error(
            extension,
            'Illegal to set private cookieStoreId in a non-private window'
            if container_download_allowed else no_permission,
            incognito=False, cookieStoreId='firefox-private')

        # Test invalid cookieStoreId download
        self.check_download_error(
            extension, 'Illegal cookieStoreId' if container_download_allowed else no_permission,
            cookieStoreId='invalid-invalid-invalid')

        normal = cookies_to_mime('cookie_normal=1')
        private = cookies_to_mime('cookie_private=1')
        container = cookies_to_mime('cookie_container=1')
        private_count = 1 if private_allowed else 0

        # Test default container search
        self.check_search(extension, {'cookieStoreId': 'firefox-default'}, 1,
                          'Default container search', cookies='cookie_normal=1')
        # Test default container search with mismatched container
        self.check_search(extension, {'mime': normal, 'cookieStoreId': 'firefox-container-1'}, 0,
                          'Default container search when container mismatched')

        # Test private container search
        if private_allowed:
            self.check_search(extension, {'cookieStoreId': 'firefox-private'}, 1,
                              'Private container search', cookies='cookie_private=1')
            # Test private container search with mismatched container
            self.check_search(extension,
                              {'mime': private, 'cookieStoreId': 'firefox-container-1'}, 0,
                              'Private container search when container mismatched')
        else:
            self.check_search(extension, {'cookieStoreId': 'firefox-private'}, 0,
                              'Private container search when private disallowed')

        # Test firefox-container-1 search
        self.check_search(extension, {'cookieStoreId': 'firefox-container-1'}, 1,
                          'firefox-container-1 search', cookies='cookie_container=1')
        # Test firefox-container-1 search with mismatched container
        self.check_search(extension, {'mime': container, 'cookieStoreId': 'firefox-default'}, 0,
                          'firefox-container-1 search when container mismatched')

        # Test default container erase with mismatched container
        self.get_result(extension, 'erase',
                        {'mime': normal, 'cookieStoreId': 'firefox-container-1'})
        self.check_search(extension, {'mime': normal}, 1,
                          'Default container search after erase with mismatched container')

        # Test private container erase with mismatched container
        self.get_result(extension, 'erase',
                        {'mime': private, 'cookieStoreId': 'firefox-container-1'})
        self.check_search(extension, {'mime': private}, private_count,
                          'Private container search after erase with mismatched container')

        # Test firefox-container-1 erase with mismatched container
        self.get_result(extension, 'erase',
                        {'mime': container, 'cookieStoreId': 'firefox-default'})
        self.check_search(extension, {'mime': container}, 1,
                          'firefox-container-1 search after erase with mismatched container')

        # Test default container erase
        self.get_result(extension, 'erase', {'cookieStoreId': 'firefox-default'})
        self.check_search(extension, {'mime': normal}, 0, 'Default container search after erase')

        # Test private container erase
        self.get_result(extension, 'erase', {'cookieStoreId': 'firefox-private'})
        # The following will also pass when incognito disabled
        self.check_search(extension, {'mime': private}, 0, 'Private container search after erase')

        # Test firefox-container-1 erase
        self.get_result(extension, 'erase', {'cookieStoreId': 'firefox-container-1'})
        self.check_search(extension, {'mime': container}, 0,
                          'firefox-container-1 search after erase')

    def populate_downloads(self, extension):
        self.get_result(extension, 'erase', {})
        self.get_result(extension, 'getDownload', {'url': DOWNLOAD_URL})
        self.get_result(extension, 'getDownload', {'url': DOWNLOAD_URL, 'incognito': True})
        self.get_result(extension, 'getDownload',
                        {'url': DOWNLOAD_URL, 'cookieStoreId': 'firefox-container-1'})

    def test_01_setup(self):
        self.set_up_cookies()

    def test_02_download_cookieStoreId(self):
        # Test extension with cookies permission and incognito enabled
        extension = self.create_download_test_extension(['cookies'], True)
        extension.startup()
        self.run_tests(extension, True, True)

        # Test extension with incognito enabled and no cookies permission
        self.populate_downloads(extension)
        no_cookies_extension = self.create_download_test_extension([], True)
        no_cookies_extension.startup()
        self.run_tests(no_cookies_extension, False, True)
        no_cookies_extension.unload()

        # Test extension with incognito disabled and no cookies permission
        self.populate_downloads(extension)
        no_cookies_and_private_extension = self.create_download_test_extension([], False)
        no_cookies_and_private_extension.startup()
        self.run_tests(no_cookies_and_private_extension, False, False)
        no_cookies_and_private_extension.unload()

        # Verify that incognito disabled test did not delete private download
        found = self.get_result(extension, 'search', {'mime': cookies_to_mime('cookie_private=1')})
        self.check(found, 'Incognito disabled does not delete private download')

        extension.unload()
