"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_redirect_StreamFilter.js.

The add-on's code is Firefox's, as it is. A content page is a tab."""

from extension_test_utils import JS, FirefoxTest

HTML = {'Content-Type': 'text/html; charset=utf-8'}


class RedirectStreamFilterTest(FirefoxTest):
    hosts = ('example.com', 'example.org')
    routes = {
        '/redir': (302, {'Location': '/target'}, b''),
        '/target': (200, {}, b'ok'),
        '/RedirectToRedir.html': (
            200, HTML, b"<script>location.href='http://example.com/redir';</script>"),
        '/iframeWithRedir.html': (
            200, HTML, b"<iframe src='http://example.com/redir'></iframe>"),
    }

    def check_redirects(self, pages):
        """Loads the test's add-on, then opens each page and expects its
        redirected request to end with the given type."""
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', 'webRequestBlocking', '*://*/*']},
            background=JS(r'''function background() {
      const closeCounts = {};
      browser.webRequest.onBeforeRequest.addListener(
        details => {
          let expectedError = "Channel redirected";
          if (details.type === "main_frame" || details.type === "sub_frame") {
            // Message differs for the reason stated at the top of this file.
            // TODO bug 1683862: Make error message more accurate.
            expectedError = "Invalid request ID";
          }

          closeCounts[details.requestId] = 0;

          let filter = browser.webRequest.filterResponseData(details.requestId);
          filter.onstart = () => {
            filter.disconnect();
            browser.test.fail("Unexpected filter.onstart");
          };
          filter.onerror = function () {
            closeCounts[details.requestId]++;
            browser.test.assertEq(expectedError, filter.error, "filter.error");
          };
        },
        { urls: ["*://*/redir"] },
        ["blocking"]
      );
      browser.webRequest.onCompleted.addListener(
        details => {
          // filter.onerror from the redirect request should be called before
          // webRequest.onCompleted of the redirection target. Regression test
          // for bug 1683189.
          browser.test.assertEq(
            1,
            closeCounts[details.requestId],
            "filter from initial, redirected request should have been closed"
          );
          browser.test.log("Intentionally canceling view-source request");
          browser.test.sendMessage("req_end", details.type);
        },
        { urls: ["*://*/target"] }
      );
    }'''))
        extension.startup()
        for url, expected in pages:
            page = self.browser.new_tab(url)
            self.is_(extension.await_message('req_end'), expected, f'the redirect of {url}')
            self.browser.close_target(page)
        extension.unload()

    def test_01_redirect_document(self):
        self.check_redirects([('http://example.com/redir', 'main_frame'),
                              ('http://example.com/iframeWithRedir.html', 'sub_frame')])

    # Cross-origin redirect = process switch.
    def test_02_redirect_document_cross_origin(self):
        self.check_redirects([('http://example.org/RedirectToRedir.html', 'main_frame'),
                              ('http://example.org/iframeWithRedir.html', 'sub_frame')])
