"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_redirects.js.

The add-ons' code is Firefox's, but for the server, which is example.com
instead of localhost with a port. Its pages name an empty icon, so that a tab
requests no favicon, which the add-ons would see. A request of Firefox's own
code (redirection_test()) is a page's fetch() here.

Left out:
- test_channel_redirect_to_extension and
  test_content_channel_redirect_to_extension, which redirect with Gecko's
  channel.redirectTo().
- test_extension_302_redirect and test_extension_redirect, which Firefox
  skips."""

import json
import random
import urllib.parse

from extension_test_utils import JS, FirefoxTest
from firefox.head_dnr import serve_every_method

SERVER_URL = 'http://example.com'
PAGE = (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><link rel="icon" href="data:,">ok')


def redirect(headers):
    query = urllib.parse.parse_qs(urllib.parse.urlparse(headers['Path']).query)
    return 302, {'Location': query['redirect_uri'][0]}, b'redirecting'


class RedirectsTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/redirect': redirect, '/dummy': PAGE, '/dummy-2': PAGE}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        serve_every_method(cls.server)

    def get_extension(self, accessible=False, background=None, blocking=True):
        manifest = {'permissions': ['webRequest', '<all_urls>']}
        if blocking:
            manifest['permissions'].append('webRequestBlocking')
        if accessible:
            manifest['web_accessible_resources'] = ['finished.html']
        extension = self.load_extension(
            manifest=manifest,
            files={
                'finished.html': '''        <!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
          </head>
          <body>
            <h1>redirected!</h1>
          </body>
        </html>''',
            },
            background=background or JS(r'''() => {
      // send the extensions public uri to the test.
      let exturi = browser.runtime.getURL("finished.html");
      browser.test.sendMessage("redirectURI", exturi);
    }'''))
        extension.startup()
        return extension

    def redirect_url(self, extension):
        """The add-on's page, and the server's address that redirects to it."""
        redirect_url = extension.await_message('redirectURI')
        return redirect_url, f'{SERVER_URL}/redirect?redirect_uri={redirect_url}'

    def fetch(self, url):
        """The final URL of a page's fetch(url), or its error."""
        page = self.open_tab(f'{SERVER_URL}/dummy')
        result = page.eval(f'fetch({json.dumps(url)})'
                           '.then(response => response.url, error => error.name)')
        self.browser.close_target(page)
        return result

    def test_01_redirect_to_non_accessible_resource(self):
        # This test verifies failure without web_accessible_resources.
        extension = self.get_extension()
        _, url = self.redirect_url(extension)
        self.is_(self.fetch(url), 'TypeError', 'expected no redirect')
        extension.unload()

    def test_02_302_redirect_to_extension(self):
        # This test makes a request against a server that redirects with a 302.
        extension = self.get_extension(True)
        redirect_url, url = self.redirect_url(extension)
        self.is_(self.fetch(url), redirect_url, 'redirect request is finished')
        extension.unload()

    def test_03_content_redirect_to_non_accessible_resource(self):
        # This test verifies failure without web_accessible_resources.
        extension = self.get_extension()
        redirect_url, url = self.redirect_url(extension)
        content_page = self.open_tab(url)
        self.assertNotIn('redirected!', content_page.eval('document.documentElement.textContent'),
                         'expected no redirect')
        self.assertNotEqual(content_page.eval('location.href'), redirect_url,
                            'expected no redirect')
        self.browser.close_target(content_page)
        extension.unload()

    def test_04_content_302_redirect_to_extension(self):
        # This test makes a request against a server that redirects with a 302.
        extension = self.get_extension(True)
        redirect_url, url = self.redirect_url(extension)
        content_page = self.open_tab(url)
        self.is_(content_page.eval('location.href'), redirect_url, 'expected redirect')
        self.browser.close_target(content_page)
        extension.unload()

    def check_web_redirect(self, background, *args):
        """The server redirects to another of its pages, while the add-on
        listens."""
        extension = self.get_extension(
            background=JS(background, '"*://example.com/*"', *args), blocking=False)
        redirect_url = f'{SERVER_URL}/dummy'
        content_page = self.open_tab(
            f'{SERVER_URL}/redirect?r={random.random()}&redirect_uri={redirect_url}')
        self.is_(content_page.eval('location.href'), redirect_url, 'expected content redirect')
        extension.await_finish('requestCompleted')
        self.browser.close_target(content_page)
        extension.unload()

    def test_05_extension_302_redirect_web(self):
        self.check_web_redirect(r'''function background(serverUrl) {
    let expectedUrls = ["/redirect", "/dummy"];
    let expected = [
      "onBeforeRequest",
      "onHeadersReceived",
      "onBeforeRedirect",
      "onBeforeRequest",
      "onHeadersReceived",
      "onResponseStarted",
      "onCompleted",
    ];
    browser.webRequest.onBeforeRequest.addListener(
      details => {
        browser.test.assertTrue(
          details.url.includes(expectedUrls.shift()),
          "onBeforeRequest url matches"
        );
        browser.test.assertEq(
          expected.shift(),
          "onBeforeRequest",
          "onBeforeRequest matches"
        );
      },
      { urls: [serverUrl] }
    );
    browser.webRequest.onHeadersReceived.addListener(
      () => {
        browser.test.assertEq(
          expected.shift(),
          "onHeadersReceived",
          "onHeadersReceived matches"
        );
      },
      { urls: [serverUrl] }
    );
    browser.webRequest.onResponseStarted.addListener(
      () => {
        browser.test.assertEq(
          expected.shift(),
          "onResponseStarted",
          "onResponseStarted matches"
        );
      },
      { urls: [serverUrl] }
    );
    browser.webRequest.onBeforeRedirect.addListener(
      details => {
        browser.test.assertTrue(
          details.redirectUrl.includes("/dummy"),
          "onBeforeRedirect matches redirectUrl"
        );
        browser.test.assertEq(
          expected.shift(),
          "onBeforeRedirect",
          "onBeforeRedirect matches"
        );
      },
      { urls: [serverUrl] }
    );
    browser.webRequest.onCompleted.addListener(
      details => {
        browser.test.assertTrue(
          details.url.includes("/dummy"),
          "onCompleted expected url received"
        );
        browser.test.assertEq(
          expected.shift(),
          "onCompleted",
          "onCompleted matches"
        );
        browser.test.notifyPass("requestCompleted");
      },
      { urls: [serverUrl] }
    );
    browser.webRequest.onErrorOccurred.addListener(
      details => {
        browser.test.log(`onErrorOccurred ${JSON.stringify(details)}`);
        browser.test.notifyFail("requestCompleted");
      },
      { urls: [serverUrl] }
    );
  }''')

    # The next three have no onBeforeRedirect listener (bug 1448599).

    def test_06_extension_302_redirect_opening(self):
        self.check_web_redirect(r'''function background(serverUrl, expected) {
    browser.webRequest.onBeforeRequest.addListener(
      details => {
        let expect = expected.shift();
        browser.test.assertEq(
          expect.event,
          "onBeforeRequest",
          "onBeforeRequest event matches"
        );
        browser.test.assertTrue(
          details.url.startsWith(expect.url),
          "onBeforeRequest url matches"
        );
        if (expected.length === 0) {
          browser.test.notifyPass("requestCompleted");
        }
      },
      { urls: [serverUrl] }
    );
  }''', json.dumps([
            {'event': 'onBeforeRequest', 'url': f'{SERVER_URL}/redirect'},
            {'event': 'onBeforeRequest', 'url': f'{SERVER_URL}/dummy'},
        ]))

    def test_07_extension_302_redirect_modify(self):
        self.check_web_redirect(r'''function background(serverUrl, expected) {
    browser.webRequest.onHeadersReceived.addListener(
      details => {
        let expect = expected.shift();
        browser.test.assertEq(
          expect.event,
          "onHeadersReceived",
          "onHeadersReceived event matches"
        );
        browser.test.assertTrue(
          details.url.startsWith(expect.url),
          "onHeadersReceived url matches"
        );
        if (expected.length === 0) {
          browser.test.notifyPass("requestCompleted");
        }
      },
      { urls: ["<all_urls>"] }
    );
  }''', json.dumps([
            {'event': 'onHeadersReceived', 'url': f'{SERVER_URL}/redirect'},
            {'event': 'onHeadersReceived', 'url': f'{SERVER_URL}/dummy'},
        ]))

    def test_08_extension_302_redirect_tracing(self):
        self.check_web_redirect(r'''function background(serverUrl, expected) {
    browser.webRequest.onCompleted.addListener(
      details => {
        let expect = expected.shift();
        browser.test.assertEq(
          expect.event,
          "onCompleted",
          "onCompleted event matches"
        );
        browser.test.assertTrue(
          details.url.startsWith(expect.url),
          "onCompleted url matches"
        );
        if (expected.length === 0) {
          browser.test.notifyPass("requestCompleted");
        }
      },
      { urls: [serverUrl] }
    );
  }''', json.dumps([
            {'event': 'onCompleted', 'url': f'{SERVER_URL}/dummy'},
        ]))

    def test_09_redirect_with_onHeadersReceived(self):
        redirect_url = f'{SERVER_URL}/dummy-2'
        extension = self.get_extension(
            background=JS(r'''function background(initialUrl, redirectUrl) {
    browser.webRequest.onCompleted.addListener(
      () => {
        browser.test.notifyPass("requestCompleted");
      },
      { urls: ["<all_urls>"] }
    );

    browser.webRequest.onHeadersReceived.addListener(
      () => {
        // Redirect to a different URL when we receive the headers of the
        // initial request.
        return { redirectUrl };
      },
      { urls: [initialUrl] },
      ["blocking"]
    );
  }''',
                          '"*://example.com/dummy"', json.dumps(redirect_url)))

        content_page = self.open_tab(f'{SERVER_URL}/dummy')
        extension.await_finish('requestCompleted')
        self.is_(content_page.eval('location.href'), redirect_url, 'expected redirect')

        self.browser.close_target(content_page)
        extension.unload()

    def test_10_no_redirect_with_location_in_onHeadersReceived(self):
        extension = self.get_extension(
            background=JS(r'''function background(initialUrl, redirectUrl) {
    browser.webRequest.onCompleted.addListener(
      ({ responseHeaders }) => {
        // Make sure that the `Location` header is set by `onHeadersReceived`.
        browser.test.assertTrue(
          responseHeaders.some(({ name, value }) => {
            return name.toLowerCase() === "location" && value === redirectUrl;
          }),
          "Location header is set"
        );

        browser.test.notifyPass("requestCompleted");
      },
      { urls: ["<all_urls>"] },
      ["responseHeaders"]
    );

    browser.webRequest.onHeadersReceived.addListener(
      ({ responseHeaders }) => {
        return {
          responseHeaders: [
            ...responseHeaders,
            // Although we set a Location header here, the request shouldn't be
            // redirected to `redirectUrl` because the status code hasn't been
            // change (and cannot be changed from there).
            { name: "Location", value: redirectUrl },
          ],
        };
      },
      { urls: [initialUrl] },
      ["blocking", "responseHeaders"]
    );
  }''',
                          '"*://example.com/dummy"', json.dumps(f'{SERVER_URL}/dummy-2')))

        initial_url = f'{SERVER_URL}/dummy'
        content_page = self.open_tab(initial_url)
        extension.await_finish('requestCompleted')
        self.is_(content_page.eval('location.href'), initial_url, 'expected no redirect')

        self.browser.close_target(content_page)
        extension.unload()
