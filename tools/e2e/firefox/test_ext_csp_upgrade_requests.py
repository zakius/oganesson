"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_csp_upgrade_requests.js.

The add-ons' code is Firefox's, but for the listener that cancels the upgraded
request: this browser has no blocking listeners in Manifest V3. The request
fails by itself, because the test's server speaks plain HTTP, and the test ends
after that. A refused fetch() has Chromium's text, "Failed to fetch"."""

from extension_test_utils import JS, FirefoxTest


class CspUpgradeRequestsTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/': (200, {}, b'ok')}

    def test_01_csp_upgrade(self):
        extension = self.load_extension(
            background=JS('''async function background() {
    browser.webRequest.onBeforeRequest.addListener(
      details => {
        browser.test.assertEq(
          details.url,
          "https://example.com/",
          "request upgraded and sent"
        );
        browser.test.sendMessage("upgraded");
      },
      {
        urls: ["https://example.com/*"],
      }
    );

    // Round-trip through ext-webRequest.js implementation to ensure that the
    // listener has been registered (workaround for bug 1300234).
    await browser.webRequest.handlerBehaviorChanged();

    await browser.test.assertRejects(
      fetch("http://example.com/"),
      "Failed to fetch",
      "request was upgraded"
    );
    browser.test.notifyPass();
  }'''),
            manifest={
                'manifest_version': 3,
                'granted_host_permissions': True,
                'host_permissions': ['*://example.com/*'],
                'permissions': ['webRequest', 'webRequestBlocking'],
            })
        extension.startup()
        extension.await_message('upgraded')
        extension.await_finish()
        extension.unload()

    def test_02_csp_noupgrade(self):
        extension = self.load_extension(
            allow_insecure_requests=True,
            background=JS('''async function background() {
    let req = await fetch("http://example.com/");
    browser.test.assertEq(
      req.url,
      "http://example.com/",
      "request not upgraded"
    );
    browser.test.notifyPass();
  }'''),
            manifest={
                'manifest_version': 3,
                'granted_host_permissions': True,
                'host_permissions': ['*://example.com/*'],
            })
        extension.startup()
        extension.await_finish()
        extension.unload()
