"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_proxy_onauthrequired.js.

The add-ons' code is Firefox's, as it is. Their proxy is head_proxy's
ProxyServer, which asks for a Basic login as Firefox's does. The page declares
no favicon, so that a tab requests nothing more, as Firefox's content page
doesn't. Firefox clears its HTTP auth cache before each task; here each has a
proxy of its own, on another port, which the cache has no login for. Left out,
as a Gecko internal: test_webRequest_auth_proxy_system, the login for a
background request of the browser's own (a system-principal XHR with
mozBackgroundRequest)."""

from extension_test_utils import JS
from firefox.head_proxy import ProxyServer, ProxyTest

CHALLENGE = {'Proxy-Authenticate': 'Basic realm="foobar"', 'Connection': 'close'}


def answer(headers):
    if 'proxy-authorization' in headers:
        return (200, {'Content-Type': 'text/html'},
                b'<!DOCTYPE html><link rel="icon" href="data:,">ok, got proxy auth')
    return 407, {'Content-Type': 'text/plain', **CHALLENGE}, b'auth required'


class ProxyOnAuthRequiredTest(ProxyTest):
    # Firefox's test pages are plain HTTP.
    prefs = {**ProxyTest.prefs, 'https_only_mode_enabled': False}

    def get_extension(self, background):
        proxy = ProxyServer(answer=answer, connect_status=407, connect_headers=CHALLENGE)
        self.addCleanup(proxy.stop)
        extension = self.load_extension(
            manifest={'permissions': ['proxy', 'webRequest', 'webRequestBlocking', '<all_urls>']},
            background=JS(background, str(proxy.port)))
        extension.startup()
        extension.await_message('ready')
        return extension

    def test_01_webRequest_auth_proxy(self):
        handling_ext = self.get_extension(r'''async function background(port) {
    let expecting = [
      "onBeforeSendHeaders",
      "onSendHeaders",
      "onAuthRequired",
      "onBeforeSendHeaders",
      "onSendHeaders",
      "onCompleted",
    ];
    browser.webRequest.onBeforeSendHeaders.addListener(
      details => {
        browser.test.log(`onBeforeSendHeaders ${JSON.stringify(details)}\n`);
        browser.test.assertEq(
          "onBeforeSendHeaders",
          expecting.shift(),
          "got expected event"
        );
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
      },
      { urls: ["<all_urls>"] }
    );

    browser.webRequest.onSendHeaders.addListener(
      details => {
        browser.test.log(`onSendHeaders ${JSON.stringify(details)}\n`);
        browser.test.assertEq(
          "onSendHeaders",
          expecting.shift(),
          "got expected event"
        );
      },
      { urls: ["<all_urls>"] }
    );

    browser.webRequest.onAuthRequired.addListener(
      details => {
        browser.test.log(`onAuthRequired ${JSON.stringify(details)}\n`);
        browser.test.assertEq(
          "onAuthRequired",
          expecting.shift(),
          "got expected event"
        );
        browser.test.assertTrue(details.isProxy, "proxied request");
        browser.test.assertEq(
          "localhost",
          details.proxyInfo.host,
          "proxy host"
        );
        browser.test.assertEq(port, details.proxyInfo.port, "proxy port");
        browser.test.assertEq("http", details.proxyInfo.type, "proxy type");
        browser.test.assertEq(
          "localhost",
          details.challenger.host,
          "proxy host"
        );
        browser.test.assertEq(port, details.challenger.port, "proxy port");
        return { authCredentials: { username: "puser", password: "ppass" } };
      },
      { urls: ["<all_urls>"] },
      ["blocking"]
    );

    browser.webRequest.onCompleted.addListener(
      details => {
        browser.test.log(`onCompleted ${JSON.stringify(details)}\n`);
        browser.test.assertEq(
          "onCompleted",
          expecting.shift(),
          "got expected event"
        );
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
          "proxy username not set by onAuthRequired"
        );
        browser.test.assertEq(
          undefined,
          details.proxyInfo.password,
          "no proxy password"
        );
        browser.test.assertEq(expecting.length, 0, "got all expected events");
        browser.test.sendMessage("done");
      },
      { urls: ["<all_urls>"] }
    );

    // Handle the proxy request.
    browser.proxy.onRequest.addListener(
      details => {
        browser.test.log(`onRequest ${JSON.stringify(details)}`);
        return [{ host: "localhost", port, type: "http" }];
      },
      { urls: ["<all_urls>"] },
      ["requestHeaders"]
    );
    browser.test.sendMessage("ready");
  }''')

        content_page = self.browser.new_tab('http://mozilla.org/')

        handling_ext.await_message('done')
        self.browser.close_target(content_page)
        handling_ext.unload()

    def test_02_webRequest_auth_proxy_https(self):
        handling_ext = self.get_extension(r'''async function background(port) {
    let authReceived = false;

    browser.webRequest.onBeforeSendHeaders.addListener(
      () => {
        if (authReceived) {
          browser.test.sendMessage("done");
          return { cancel: true };
        }
      },
      { urls: ["<all_urls>"] },
      ["blocking"]
    );

    browser.webRequest.onAuthRequired.addListener(
      () => {
        authReceived = true;
        return { authCredentials: { username: "puser", password: "ppass" } };
      },
      { urls: ["<all_urls>"] },
      ["blocking"]
    );

    // Handle the proxy request.
    browser.proxy.onRequest.addListener(
      details => {
        browser.test.log(`onRequest ${JSON.stringify(details)}`);
        return [{ host: "localhost", port, type: "http" }];
      },
      { urls: ["<all_urls>"] },
      ["requestHeaders"]
    );
    browser.test.sendMessage("ready");
  }''')

        content_page = self.browser.new_tab('https://407.example.com/')

        handling_ext.await_message('done')
        self.browser.close_target(content_page)
        handling_ext.unload()
