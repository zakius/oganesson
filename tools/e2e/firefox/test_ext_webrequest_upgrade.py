"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_webrequest_upgrade.html.

The add-ons' code is Firefox's, as it is."""

from extension_test_utils import JS
from firefox.head_mochitest import DIR
from firefox.head_webrequest import WebRequestTest


class WebRequestUpgradeTest(WebRequestTest):

    def check_upgrade(self, host, url, background):
        extension = self.load_extension(
            manifest={
                'permissions': [
                    'webRequest',
                    'webRequestBlocking',
                    f'*://{host}/tests/*',
                ],
            },
            background=JS(background))
        extension.startup()
        win = self.browser.new_tab(url)
        extension.await_message('finished')
        self.browser.close_target(win)
        extension.unload()

    # As in Firefox, https://mochi.test:8888/ has no server: the page itself
    # doesn't load.

    def test_01_webRequest_upgrade(self):
        self.check_upgrade('mochi.test', f'http://mochi.test:8888{DIR}/file_mixed.html',
                           r'''function background() {
      browser.webRequest.onSendHeaders.addListener((details) => {
        // At this point, the request should have been upgraded.
        browser.test.assertTrue(details.url.startsWith("https:"), "request is upgraded");
        browser.test.assertTrue(details.url.includes("file_sample"), "redirect after upgrade worked");
        // Note: although not significant for the test assertions, note that
        // the requested file won't load - https://mochi.test:8888/ does not
        // resolve to anything on the test server.
        browser.test.sendMessage("finished");
      }, {urls: ["*://mochi.test/tests/*"]});

      browser.webRequest.onBeforeRequest.addListener((details) => {
        browser.test.log(`onBeforeRequest ${details.requestId} ${details.url}`);
        let url = new URL(details.url);
        if (url.protocol == "http:") {
          return {upgradeToSecure: true};
        }
        // After the channel is initially upgraded, we get another onBeforeRequest
        // call.  Here we can redirect again to a new url.
        if (details.url.includes("file_mixed.html")) {
          let redirectUrl = new URL("file_sample.html", details.url).href;
          return {redirectUrl};
        }
      }, {urls: ["*://mochi.test/tests/*"]}, ["blocking"]);
    }''')

    def test_02_webRequest_redirect_wins(self):
        self.check_upgrade('mochi.test', f'http://mochi.test:8888{DIR}/file_mixed.html',
                           r'''function background() {
      browser.webRequest.onSendHeaders.addListener((details) => {
        // At this point, the request should have been redirected instead of upgraded.
        browser.test.assertTrue(details.url.includes("file_sample"), "request was redirected");
        browser.test.sendMessage("finished");
      }, {urls: ["*://mochi.test/tests/*"]});

      browser.webRequest.onBeforeRequest.addListener((details) => {
        if (details.url.includes("file_mixed.html")) {
          let redirectUrl = new URL("file_sample.html", details.url).href;
          return {upgradeToSecure: true, redirectUrl};
        }
      }, {urls: ["*://mochi.test/tests/*"]}, ["blocking"]);
    }''')

    # Test that there is no infinite redirect loop when upgradeToSecure is used
    # on https. This test checks that the redirect chain is: http -> https ->
    # done.
    def test_03_upgradeToSecure_for_https_is_noop(self):
        self.check_upgrade('example.com', f'http://example.com{DIR}/file_sample.html',
                           r'''function background() {
      let count = 0;
      browser.webRequest.onBeforeRequest.addListener(
        details => {
          browser.test.log(`onBeforeRequest ${details.requestId} ${details.url}`);
          ++count;
          if (details.url.startsWith("http:")) {
            browser.test.assertEq(1, count, "Initial request is http:");
          } else {
            browser.test.assertEq(2, count, "Second request is https:");
          }
          return {upgradeToSecure: true};
        },
        { urls: ["*://example.com/tests/*file_sample.html"] },
        ["blocking"]
      );
      browser.webRequest.onCompleted.addListener(
        details => {
          browser.test.log(`onCompleted ${details.requestId} ${details.url}`);
          browser.test.assertTrue(details.url.startsWith("https"), "is https");
          browser.test.assertEq(2, count, "Seen two requests (http + https)");
          browser.test.sendMessage("finished");
        },
        { urls: ["*://example.com/tests/*file_sample.html"] },
      );
    }''')
