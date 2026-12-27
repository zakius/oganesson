"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_same_site_redirects.js.

Various redirects, and whether SameSite cookies are sent: from start (302) to
found (a script) to redir (302) to final. The add-on's page is Firefox's, as it
is. Firefox's prefs, in this browser's form, are those of
test_ext_cookies_firstParty.py: third-party cookies are allowed, and the
SameSite=None cookies are Secure, on hosts that count as secure.

One difference is kept on purpose, where Chromium is stricter: with access to
only some hosts of the way, Firefox sends SameSite cookies to each host that the
add-on has access to. Chromium wants access to every host of a chain of
redirects, and to the page that started it, so final gets no SameSite cookie.
The last task leaves out what final gets."""

from extension_test_utils import FirefoxTest
from harness import wait_for

HOSTS = tuple(f'{name}.example.net' for name in ('start', 'found', 'redir', 'final'))
URL_START = 'http://start.example.net/start'
ALL_COOKIES = [{f'{name}-none=1', f'{name}-lax=1', f'{name}-strict=1'}
               for name in ('start', 'found', 'redir')]


def send_cookies(prefix, suffix=''):
    return [f'{prefix}-none=1; sameSite=none; Secure; domain=example.net{suffix}',
            f'{prefix}-lax=1; sameSite=lax; domain=example.net{suffix}',
            f'{prefix}-strict=1; sameSite=strict; domain=example.net{suffix}']


def delete_cookies(prefix):
    return send_cookies(prefix, '; expires=Thu, 01 Jan 1970 00:00:00 GMT')


class SameSiteRedirectsTest(FirefoxTest):
    hosts = HOSTS
    routes = {
        '/start': (302, {'Set-Cookie': send_cookies('start'),
                         'Location': 'http://found.example.net/found'}, b''),
        '/found': (200, {'Content-Type': 'text/html; charset=utf-8',
                         'Set-Cookie': delete_cookies('start') + send_cookies('found')},
                   b'<script>location = "http://redir.example.net/redir";</script>'),
        '/redir': (302, {'Set-Cookie': delete_cookies('found') + send_cookies('redir'),
                         'Location': 'http://final.example.net/final'}, b''),
        '/final': (302, {'Set-Cookie': delete_cookies('redir') + delete_cookies('start'),
                         'Location': '/final_and_clean'}, b''),
        '/final_and_clean': (200, {'Content-Type': 'text/html'}, b''),
    }
    prefs = {'profile': {'cookie_controls_mode': 0}}
    browser_args = (*FirefoxTest.browser_args, '--unsafely-treat-insecure-origin-as-secure='
                    + ','.join(f'http://{host}' for host in HOSTS))

    def received_cookies(self, path):
        return set(filter(None, self.server.headers[path].get('Cookie', '').split('; ')))

    def cookies_for_load(self, url):
        """The cookies that /found, /redir and /final get when `url` loads."""
        self.server.requests.clear()
        page = self.open_tab(url)
        wait_for(lambda: '/final_and_clean' in self.server.requests, what='/final_and_clean')
        self.browser.close_target(page)
        self.assertEqual(self.received_cookies('/start'), set(), 'No cookies at start of test')
        self.assertEqual(self.received_cookies('/final_and_clean'), set(), 'Cookies cleaned up')
        return [self.received_cookies(path) for path in ('/found', '/redir', '/final')]

    def cookies_for_load_in_extension(self, permissions):
        """Loads the page as a child frame of an add-on with `permissions`."""
        extension = self.load_extension(
            manifest={'permissions': permissions},
            files={'embedder.html': f'<iframe src="{URL_START}"></iframe>'})
        extension.startup()
        cookies = self.cookies_for_load(f'chrome-extension://{extension.id}/embedder.html')
        extension.unload()
        return cookies

    # First verify that our expectations match with the actual behavior on the web.
    def test_01_verify_firstparty_web_behavior(self):
        self.assertEqual(self.cookies_for_load(URL_START), ALL_COOKIES)

    # Verify that an extension without permission behaves like a third-party page.
    def test_02_samesite_is_foreign_without_host_permissions(self):
        self.assertEqual(self.cookies_for_load_in_extension([]),
                         [{'start-none=1'}, {'found-none=1'}, {'redir-none=1'}])

    # When an extension has permissions for the site, cookies should be included.
    def test_03_wildcard_host_permissions_enable_samesite_cookies(self):
        self.assertEqual(self.cookies_for_load_in_extension(['*://*.example.net/*']), ALL_COOKIES)

    def test_04_explicit_host_permissions_enable_samesite_cookies(self):
        self.assertEqual(self.cookies_for_load_in_extension([f'*://{host}/*' for host in HOSTS]),
                         ALL_COOKIES)

    # When an extension does not have host permissions for all sites, but only
    # some, then same-site cookies are only included in requests with the right
    # permissions.
    def test_05_some_host_permissions_enable_some_samesite_cookies(self):
        cookies = self.cookies_for_load_in_extension(
            ['*://start.example.net/*', '*://final.example.net/*'])
        # No permission for found.example.net, nor for redir.example.net.
        self.assertEqual(cookies[:2], [{'start-none=1'}, {'found-none=1'}])
