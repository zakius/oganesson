"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_viewsource.js.

The add-on's code is Firefox's, but for the server's port: the server is
example.com here, without one."""

from extension_test_utils import JS, FirefoxTest


class WebRequestViewSourceTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/dummy': (200, {}, b'ok')}

    def test_01_webRequest_viewsource(self):
        background = r'''function background(serverPort) {
    browser.proxy.onRequest.addListener(
      details => {
        if (details.url === `http://example.com:${serverPort}/dummy`) {
          browser.test.assertTrue(
            true,
            "viewsource protocol worked in proxy request"
          );
          browser.test.sendMessage("proxied");
        }
      },
      { urls: ["<all_urls>"] }
    );

    browser.webRequest.onBeforeRequest.addListener(
      details => {
        browser.test.assertEq(
          `http://example.com:${serverPort}/redirect`,
          details.url,
          "viewsource protocol worked in webRequest"
        );
        browser.test.sendMessage("viewed");
        return { redirectUrl: `http://example.com:${serverPort}/dummy` };
      },
      { urls: ["http://example.com/redirect"] },
      ["blocking"]
    );

    browser.webRequest.onBeforeRequest.addListener(
      details => {
        browser.test.assertEq(
          `http://example.com:${serverPort}/dummy`,
          details.url,
          "viewsource protocol worked in webRequest"
        );
        browser.test.sendMessage("redirected");
        return { cancel: true };
      },
      { urls: ["http://example.com/dummy"] },
      ["blocking"]
    );

    browser.webRequest.onCompleted.addListener(
      () => {
        // If cancel fails we get onCompleted.
        browser.test.fail("onCompleted received");
      },
      { urls: ["http://example.com/dummy"] }
    );

    browser.webRequest.onErrorOccurred.addListener(
      details => {
        browser.test.assertEq(
          details.error,
          "NS_ERROR_ABORT",
          "request cancelled"
        );
        browser.test.sendMessage("cancelled");
      },
      { urls: ["http://example.com/dummy"] }
    );
  }'''
        extension = self.load_extension(
            manifest={
                'permissions': ['proxy', 'webRequest', 'webRequestBlocking', '<all_urls>'],
            },
            background=JS(background.replace(':${serverPort}', '')))
        extension.startup()

        content_page = self.browser.new_tab('view-source:http://example.com/redirect')
        for message in ('proxied', 'viewed', 'redirected', 'cancelled'):
            extension.await_message(message)

        self.browser.close_target(content_page)
        extension.unload()
