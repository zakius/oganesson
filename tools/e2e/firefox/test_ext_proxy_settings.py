"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_proxy_settings.js.

The add-on's code is Firefox's, as it is. Its proxy is head_proxy's
ProxyServer, and Firefox's content page a tab, whose page declares no favicon,
so that the tab requests nothing more. The prefs that Firefox's test reads,
network.proxy.http and http_port, are the browser's proxy pref here."""

from extension_test_utils import JS
from firefox.head_proxy import ProxyServer, ProxyTest

PAGE = (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><link rel="icon" href="data:,">ok')


class ProxySettingsTest(ProxyTest):

    @classmethod
    def setUpClass(cls):
        cls.proxy = ProxyServer(answer=PAGE)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.proxy.stop()

    def test_01_proxy_settings(self):
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'proxy.settings@mochi.test'}},
                'permissions': ['proxy', 'webRequest', '<all_urls>'],
            },
            background=JS('''async function background(host, port) {
    browser.webRequest.onBeforeRequest.addListener(
      details => {
        browser.test.assertEq(
          host,
          details.proxyInfo.host,
          "proxy host matched"
        );
        browser.test.assertEq(
          port,
          details.proxyInfo.port,
          "proxy port matched"
        );
      },
      { urls: ["http://example.com/*"] }
    );
    browser.webRequest.onCompleted.addListener(
      () => {
        browser.test.notifyPass("proxytest");
      },
      { urls: ["http://example.com/*"] }
    );
    browser.webRequest.onErrorOccurred.addListener(
      () => {
        browser.test.notifyFail("proxytest");
      },
      { urls: ["http://example.com/*"] }
    );

    // Wait for the settings before testing a request.
    await browser.proxy.settings.set({
      value: {
        proxyType: "manual",
        http: `${host}:${port}`,
      },
    });
    browser.test.sendMessage("ready");
  }''', '"127.0.0.1"', str(self.proxy.port)))
        extension.startup()
        extension.await_message('ready')
        self.equal(self.browser.profile_prefs()['proxy']['value']['server'],
                   f'http=127.0.0.1:{self.proxy.port}', 'proxy address and port are set')

        content_page = self.browser.new_tab('http://example.com/fubar')
        extension.await_finish('proxytest')
        self.ok(('http', 'http://example.com/fubar') in self.proxy.requests,
                'The request went through the proxy')
        self.browser.close_target(content_page)
        extension.unload()
