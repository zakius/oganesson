"""Port of Firefox's toolkit/components/extensions/test/xpcshell/
test_ext_proxy_authorization_via_proxyinfo.js.

The add-on's code is Firefox's, as it is. Its proxy is head_proxy's
ProxyServer, which answers a request without Proxy-Authorization with 407, as
Firefox's does. The page declares no favicon, so that a tab requests nothing
more, as Firefox's content page doesn't. Firefox clears its HTTP auth cache
first; this browser is new."""

import json

from extension_test_utils import JS
from firefox.head_proxy import ProxyServer, ProxyTest

PROXY_TOKEN = 'this_is_my_pass'


def answer(headers):
    if 'proxy-authorization' in headers:
        body = '<!DOCTYPE html><link rel="icon" href="data:,">' + headers['proxy-authorization']
        return 200, {'Content-Type': 'text/html'}, body.encode()
    return (407, {'Content-Type': 'text/plain', 'Proxy-Authenticate': 'UnknownMeantToFail',
                  'Connection': 'close'}, b'auth required')


class ProxyAuthorizationViaProxyInfoTest(ProxyTest):
    # Firefox's test pages are plain HTTP.
    prefs = {**ProxyTest.prefs, 'https_only_mode_enabled': False}

    def test_01_webRequest_auth_proxy(self):
        proxy = ProxyServer(answer=answer)
        self.addCleanup(proxy.stop)
        extension = self.load_extension(
            manifest={'permissions': ['proxy', 'webRequest', 'webRequestBlocking', '<all_urls>']},
            background=JS(r'''function background(port, proxyToken) {
    browser.webRequest.onCompleted.addListener(
      details => {
        browser.test.log(`onCompleted ${JSON.stringify(details)}\n`);
        browser.test.assertEq(
          "localhost",
          details.proxyInfo.host,
          "proxy host"
        );
        browser.test.assertEq(port, details.proxyInfo.port, "proxy port");
        browser.test.assertEq("http", details.proxyInfo.type, "proxy type");
        browser.test.assertEq(
          "",
          details.proxyInfo.username,
          "proxy username not set"
        );
        browser.test.assertEq(
          proxyToken,
          details.proxyInfo.proxyAuthorizationHeader,
          "proxy authorization header"
        );
        browser.test.assertEq(
          proxyToken,
          details.proxyInfo.connectionIsolationKey,
          "proxy connection isolation"
        );

        browser.test.notifyPass("requestCompleted");
      },
      { urls: ["<all_urls>"] }
    );

    browser.webRequest.onAuthRequired.addListener(
      () => {
        // Using proxyAuthorizationHeader should prevent an auth request coming to us in the extension.
        browser.test.fail("onAuthRequired");
      },
      { urls: ["<all_urls>"] },
      ["blocking"]
    );

    // Handle the proxy request.
    browser.proxy.onRequest.addListener(
      details => {
        browser.test.log(`onRequest ${JSON.stringify(details)}`);
        return [
          {
            host: "localhost",
            port,
            type: "http",
            proxyAuthorizationHeader: proxyToken,
            connectionIsolationKey: proxyToken,
          },
        ];
      },
      { urls: ["<all_urls>"] },
      ["requestHeaders"]
    );
  }''', str(proxy.port), json.dumps(PROXY_TOKEN)))
        extension.startup()

        content_page = self.browser.new_tab('http://mozilla.org/')

        extension.await_finish('requestCompleted')
        self.browser.close_target(content_page)
        extension.unload()
