"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_proxy_startup.js.

The add-ons' code is Firefox's, as it is. Firefox's restart of the add-on
manager is a restart of the browser (restart_browser()). Firefox makes the
requests after a restart while it holds the background page back. Here the
browser starts the page as it loads the add-on, so the requests come as early
as a user can make them: from pages that the browser opens as it starts, from
its command line. The second task's page, /early, is the port's own, and
fetches both URLs as it loads. The non-proxied server serves
proxied.example.com too, so that a request that misses the add-on's proxy
shows in its count.

Firefox's test sees that its redirected request doesn't start the background
page, and so didn't ask proxy.onRequest. The port has an add-on of its own for
that, which fails the test when proxy.onRequest gets the request.

Left out, as Gecko internals: the events background-script-event and
start-background-script and the background's state (backgroundState,
awaitBackgroundStarted()), notifyEarlyStartup(), and the pref
extensions.webextensions.early_background_wakeup_on_request, which chooses
when Gecko starts the page. Firefox restarts once with the pref off and once
with it on; the port's two restarts are the same but for their requests."""

import json
from urllib.parse import urlparse

from extension_test_utils import JS, FirefoxTest
from firefox.head_proxy import ProxyServer

TEXT = {'Content-Type': 'text/plain'}
EARLY = b'''<!DOCTYPE html><script>
const get = url => fetch(url).then(response => response.text(), error => `${error}`);
const wrPromise = get("http://example.com/wr");
const proxyPromise = get("http://example.com/?proxy");
</script>'''


class ProxyStartupTest(FirefoxTest):
    hosts = ('example.com', 'proxied.example.com')
    routes = {
        '/': (200, TEXT, b'ok'),
        '/early': (200, {'Content-Type': 'text/html'}, EARLY),
    }

    def fetch(self, origin, url):
        """ExtensionTestUtils.fetch(origin, url): the text of `url`, fetched
        by a page at `origin`."""
        page = self.open_tab(origin)
        try:
            return self.fetch_from(page, url)
        finally:
            self.browser.close_target(page)

    @staticmethod
    def fetch_from(page, url):
        return page.eval(f'fetch({json.dumps(url)}).then(r => r.text(), e => `${{e}}`)')

    def early_page(self, url):
        """The page at `url` that the browser opened as it started."""
        page = self.browser.page(url)
        page.wait_loaded(url)
        return page

    # Test that a proxy listener during startup does not immediately
    # start the background page, but the event is queued until the background
    # page is started.
    def test_01_proxy_startup(self):
        proxy = ProxyServer(answer=(200, TEXT, b'ok'))
        self.addCleanup(proxy.stop)

        def check_requests(proxied, non_proxied):
            # Firefox's servers count the requests for "/", not the pages'
            # fetches of "undefined" (below) nor their favicons.
            urls = [urlparse(request[1]) for request in proxy.requests if request[0] == 'http']
            self.is_(len([u for u in urls if (u.hostname, u.path) == ('proxied.example.com', '/')]),
                     proxied, 'proxied request ok')
            self.is_(self.server.requests.count('/'), non_proxied, 'non proxied request ok')

        proxy_info = {
            'host': 'localhost',
            'port': proxy.port,
            'type': 'http',
        }

        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'permissions': ['proxy', 'http://proxied.example.com/*'],
            },
            background=JS(r'''function background(proxyInfo) {
    browser.proxy.onRequest.addListener(
      details => {
        // ignore speculative requests
        if (details.type == "xmlhttprequest") {
          browser.test.sendMessage("saw-request");
        }
        return proxyInfo;
      },
      { urls: ["<all_urls>"] }
    );
  }''', json.dumps(proxy_info)))

        extension.startup()

        # Initial requests to test the proxy and non-proxied servers. Firefox
        # gives fetch() no second URL here: a page loads the first one, the
        # request that the server counts, and then fetches "undefined", the
        # request of type "xmlhttprequest" that the add-on reports.
        self.fetch('http://proxied.example.com/?a=0', 'undefined')
        extension.await_message('saw-request')
        check_requests(proxied=1, non_proxied=0)

        self.fetch('http://example.com/?a=0', 'undefined')
        check_requests(proxied=1, non_proxied=1)

        # A non-proxied request, to make sure the startup listeners are using
        # the extensions filters/etc, and a request that the extension will
        # proxy once it is started.
        self.restart_browser('http://example.com/?a=1', 'http://proxied.example.com/?a=1')
        self.early_page('http://example.com/?a=1')
        page = self.early_page('http://proxied.example.com/?a=1')
        self.fetch_from(page, 'undefined')
        extension.await_message('saw-request')

        # Verify our proxied request finishes properly and that the
        # request was not handled via our non-proxied server.
        check_requests(proxied=2, non_proxied=2)

        # Firefox's retry, with early_background_wakeup_on_request=true.
        self.restart_browser('http://proxied.example.com/?a=2')
        page = self.early_page('http://proxied.example.com/?a=2')
        self.fetch_from(page, 'undefined')
        extension.await_message('saw-request')
        check_requests(proxied=3, non_proxied=2)

        extension.unload()

    def test_02_webRequest_before_proxy(self):
        # The port's own: sees whether proxy.onRequest gets the request that
        # webRequest redirects.
        witness = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'permissions': ['proxy', 'http://example.com/*'],
            },
            background=JS(r'''function() {
      browser.proxy.onRequest.addListener(
        () => {
          browser.test.fail("proxy.onRequest got the request that webRequest redirects");
        },
        { urls: ["*://example.com/wr"] }
      );
    }'''))
        witness.startup()

        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'permissions': [
                    'proxy',
                    'webRequest',
                    'webRequestBlocking',
                    'http://example.com/*',
                ],
            },
            background=JS(r'''function background() {
    browser.webRequest.onBeforeRequest.addListener(
      () => {
        return { redirectUrl: "data:,response_from_webRequest" };
      },
      {
        urls: ["*://example.com/wr"],
        types: ["xmlhttprequest"],
      },
      ["blocking"]
    );
    browser.proxy.onRequest.addListener(
      () => {
        browser.test.sendMessage("seen_proxy_request");
      },
      {
        urls: ["*://example.com/?proxy"],
        types: ["xmlhttprequest"],
      }
    );
  }'''))
        extension.startup()
        res = self.fetch('http://example.com/', 'http://example.com/wr')
        self.is_(res, 'response_from_webRequest', 'Request succeeded')

        self.restart_browser('http://example.com/early')
        page = self.early_page('http://example.com/early')
        self.is_(page.eval('proxyPromise'), 'ok', 'Got /?proxy response')
        self.is_(page.eval('wrPromise'), 'response_from_webRequest', 'Got /wr reply')
        extension.await_message('seen_proxy_request')
        extension.unload()
        witness.unload()
