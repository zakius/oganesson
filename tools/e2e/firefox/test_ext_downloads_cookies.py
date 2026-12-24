"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_downloads_cookies.js.

The add-on's code is Firefox's, as it is. Firefox's prefs, in this browser's
form:

- network.cookie.sameSite.noneRequiresSecure off, so that the test server's
  SameSite=None cookie, which isn't Secure, is taken: Chromium always refuses
  one, and Firefox's test turns the rule off only because its server has no
  HTTPS. Here that cookie is Secure, and the test's hosts count as secure
  (--unsafely-treat-insecure-origin-as-secure).
- network.cookie.cookieBehavior BEHAVIOR_REJECT_FOREIGN: the setting that blocks
  third-party cookies. The class starts with them allowed.
- browser.privatebrowsing.autostart: the policy that forces private windows
  (the pref incognito.mode_availability, at 2), in a browser of its own.
- dom.security.https_first_pbm off: FirefoxTest turns HTTPS-First Mode off in
  private windows.

Downloads go to the Downloads folder of the browser's own temporary HOME,
without asking where (the class's prefs), for the folder of Firefox's setup
task. loadContentPage() is a tab, and with privateBrowsing a private window that
a helper add-on opens: DevTools opens no tab in a browser that forces private
windows. Left out: UrlClassifierTestUtils, which lists itisatracker.org in
Gecko's tracking protection.

Two differences are kept or worked around:

- Without a host permission (test_04), the checks expect no SameSite=Strict
  cookie, where Firefox sends it: the request comes from the add-on's origin,
  another site, and Chromium's cookie rules stay.
- When private windows are forced (test_05), extension.inIncognitoContext is
  false in an add-on's background here, a gap, where Firefox has true. The
  add-on asks for the private download itself, and the user answers the save
  dialog, which Chromium always shows for one."""

import urllib.parse

from extension_test_utils import JS, FirefoxTest
from firefox.head_privacy import BEHAVIOR_ACCEPT, BEHAVIOR_REJECT_FOREIGN, set_preference

HOSTS = ('example.net', 'itisatracker.org')
ALL_COOKIES = 'c_none=1; c_lax=1; c_strict=1'
CROSS_SITE_COOKIES = 'c_none=1; c_lax=1'
# policy::IncognitoModeAvailability::kForced.
FORCED = 2


def mirror_cookies(headers):
    # Assign the result through the MIME-type, to make it easier to read the
    # result via the downloads API. Response of length 7.
    cookies = urllib.parse.quote(headers.get('Cookie', ''), safe="!~*'()")
    return 200, {'Content-Type': f'dummy/{cookies}'}, b'1234567'


BACKGROUND = JS(r'''function background() {
      async function getCookiesForDownload(url) {
        let donePromise = new Promise(resolve => {
          browser.downloads.onChanged.addListener(async delta => {
            if (delta.state?.current === "complete") {
              resolve(delta.id);
            }
          });
        });
        // TODO bug 1653636: Remove this when the correct browsing mode is used.
        const incognito = browser.extension.inIncognitoContext;
        let downloadId = await browser.downloads.download({ url, incognito });
        browser.test.assertEq(await donePromise, downloadId, "got download");
        let [download] = await browser.downloads.search({ id: downloadId });
        browser.test.log(`Download results: ${JSON.stringify(download)}`);

        // Delete the file since we aren't interested in it.
        // TODO bug 1654819: On Windows the file may be recreated.
        await browser.downloads.removeFile(download.id);
        // Sanity check to verify that we got the result from /download.
        browser.test.assertEq(7, download.fileSize, "download succeeded");

        // The "/download" endpoint mirrors received cookies via Content-Type.
        let cookies = decodeURIComponent(download.mime.replace("dummy/", ""));
        return cookies;
      }

      browser.test.onMessage.addListener(async url => {
        browser.test.sendMessage("result", await getCookiesForDownload(url));
      });
    }''')
PRIVATE_BACKGROUND = JS(BACKGROUND.source.replace(
    'const incognito = browser.extension.inIncognitoContext;', 'const incognito = true;'))

# Opens a URL in a private window, and says when it has loaded.
PRIVATE_PAGE = JS(r'''function background() {
  browser.test.onMessage.addListener(async url => {
    const { id } = await browser.windows.create({ url, incognito: true });
    for (;;) {
      const [tab] = await browser.tabs.query({ windowId: id });
      if (tab.url === url && tab.status === "complete") {
        break;
      }
      await new Promise(resolve => setTimeout(resolve, 100));
    }
    browser.test.sendMessage("loaded");
  });
}''')


class DownloadsCookiesBase(FirefoxTest):
    hosts = HOSTS
    routes = {
        '/setcookies': (200, {'Content-Type': 'text/html; charset=utf-8',
                              'Set-Cookie': ['c_none=1; sameSite=none; Secure',
                                             'c_lax=1; sameSite=lax',
                                             'c_strict=1; sameSite=strict']}, b''),
        '/download': mirror_cookies,
        '/redirect': (302, {'Location': '/download'}, b''),
    }
    prefs = {'download': {'prompt_for_download': False}, 'profile': {'cookie_controls_mode': 0}}
    browser_args = (*FirefoxTest.browser_args, '--unsafely-treat-insecure-origin-as-secure='
                    + ','.join(f'http://{host}' for host in HOSTS))

    def create_download_test_extension(self, *extra_permissions, background=BACKGROUND):
        return self.load_extension(
            manifest={'permissions': ['downloads', *extra_permissions]},
            incognito_override='spanning', background=background)

    def check_cookies(self, extension, url, expected, message, private=False):
        """downloadAndGetCookies() gives `expected`."""
        extension.send_message(url)
        if private:
            self.browser.answer_save_dialog()
        self.is_(extension.await_message('result'), expected, message)

    def check_without_third_party_cookies(self, extension, expected):
        set_preference(self, 'network.cookie.cookieBehavior', BEHAVIOR_REJECT_FOREIGN)
        try:
            self.check_cookies(
                extension, 'http://example.net/download', expected,
                'Cookies for downloads.download with all third-party cookies disabled')
        finally:
            set_preference(self, 'network.cookie.cookieBehavior', BEHAVIOR_ACCEPT)


class DownloadsCookiesTest(DownloadsCookiesBase):

    def test_01_setup(self):
        # Generate cookies for use in this test.
        for host in HOSTS:
            self.browser.close_target(self.open_tab(f'http://{host}/setcookies'))

    # Checks that (sameSite) cookies are included in download requests.
    def test_02_download_cookies_basic(self):
        extension = self.create_download_test_extension('*://example.net/*')
        extension.startup()
        self.check_cookies(extension, 'http://example.net/download', ALL_COOKIES,
                           'Cookies for downloads.download with sameSite cookies')
        self.check_cookies(extension, 'http://example.net/redirect', ALL_COOKIES,
                           'Cookies for downloads.download with redirect')
        self.check_without_third_party_cookies(extension, ALL_COOKIES)
        extension.unload()

    # Checks that (sameSite) cookies are included even when tracking protection
    # would block cookies from third-party requests.
    def test_03_download_cookies_from_tracker_url(self):
        extension = self.create_download_test_extension('*://itisatracker.org/*')
        extension.startup()
        self.check_cookies(extension, 'http://itisatracker.org/download', ALL_COOKIES,
                           'Cookies for downloads.download of itisatracker.org')
        extension.unload()

    # Checks that cookies are included even without host permissions, but
    # SameSite=Strict ones.
    def test_04_download_cookies_without_host_permissions(self):
        extension = self.create_download_test_extension()
        extension.startup()
        self.check_cookies(extension, 'http://example.net/download', CROSS_SITE_COOKIES,
                           'Cookies for downloads.download without host permissions')
        self.check_cookies(extension, 'http://itisatracker.org/download', CROSS_SITE_COOKIES,
                           'Cookies for downloads.download of itisatracker.org')
        self.check_without_third_party_cookies(extension, CROSS_SITE_COOKIES)
        extension.unload()


class DownloadsCookiesPermaPrivateTest(DownloadsCookiesBase):
    prefs = {**DownloadsCookiesBase.prefs, 'incognito': {'mode_availability': FORCED}}

    # Checks that (sameSite) cookies from private browsing are included.
    def test_05_download_cookies_in_perma_private_browsing(self):
        extension = self.create_download_test_extension(
            '*://example.net/*', background=PRIVATE_BACKGROUND)
        extension.startup()
        self.check_cookies(extension, 'http://example.net/download', '',
                           'Initially no cookies in permanent private browsing mode', private=True)

        content_page = self.load_extension(
            manifest={'permissions': ['tabs']}, incognito_override='spanning',
            background=PRIVATE_PAGE)
        content_page.startup()
        content_page.send_message('http://example.net/setcookies')
        content_page.await_message('loaded')

        self.check_cookies(extension, 'http://example.net/download', ALL_COOKIES,
                           'Cookies for downloads.download in perma-private-browsing mode',
                           private=True)
        extension.unload()
        content_page.unload()
