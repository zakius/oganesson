"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_webRequest_cookies.js.

Firefox's test uses Gecko's WebRequest module; here its listeners are an
add-on's, with the test's checks as browser.test's. The listeners look for
"set-cookie", as Firefox names the header; the server sends it in lower case,
since this browser gives the name as the server sent it."""

from extension_test_utils import JS, FirefoxTest

URL = 'http://example.com/'


def cookies(headers):
    page = b'<!DOCTYPE html><link rel="icon" href="data:,">'
    html = {'Content-Type': 'text/html'}
    value = headers.get('Cookie')
    if not value:
        return 200, {**html, 'set-cookie': 'foopy=1'}, page + b'cookie-not-present'
    if value == 'blinky=1':
        html['set-cookie'] = 'dinky=1'
    return 200, html, page + b'cookie-present'


class WebRequestCookiesTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/': cookies}

    def test_01_cookies(self):
        # First load the URL so that we set cookie foopy=1.
        content_page = self.open_tab(URL)
        self.browser.close_target(content_page)

        # Now load with WebRequest set up.
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', 'webRequestBlocking', '<all_urls>']},
            background=JS(r'''function background(URL) {
      let countBefore = 0;
      let countAfter = 0;

      function onBeforeSendHeaders(details) {
        if (details.url != URL) {
          return undefined;
        }

        countBefore++;

        let found = false;
        let headers = [];
        for (let { name, value } of details.requestHeaders) {
          if (name == "Cookie") {
            browser.test.assertEq(value, "foopy=1", "Cookie is correct");
            headers.push({ name, value: "blinky=1" });
            found = true;
          } else {
            headers.push({ name, value });
          }
        }
        browser.test.assertTrue(found, "Saw cookie header");
        browser.test.assertEq(countBefore, 1, "onBeforeSendHeaders hit once");

        return { requestHeaders: headers };
      }

      function onResponseStarted(details) {
        if (details.url != URL) {
          return;
        }

        countAfter++;

        let found = false;
        for (let { name, value } of details.responseHeaders) {
          if (name == "set-cookie") {
            browser.test.assertEq(value, "dinky=1", "Cookie is correct");
            found = true;
          }
        }
        browser.test.assertTrue(found, "Saw cookie header");
        browser.test.assertEq(countAfter, 1, "onResponseStarted hit once");
        browser.test.sendMessage("done");
      }

      browser.webRequest.onBeforeSendHeaders.addListener(
        onBeforeSendHeaders,
        { urls: ["<all_urls>"] },
        ["blocking", "requestHeaders"]
      );
      browser.webRequest.onResponseStarted.addListener(
        onResponseStarted,
        { urls: ["<all_urls>"] },
        ["responseHeaders"]
      );
    }''', f'"{URL}"'))
        extension.startup()

        content_page = self.open_tab(URL)
        extension.await_message('done')
        self.browser.close_target(content_page)
        extension.unload()
