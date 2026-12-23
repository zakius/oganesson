"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_viewsource_StreamFilter.js.

The add-ons' code is Firefox's, as it is. A content page is a tab. The server is
example.com, not 127.0.0.1 with a port."""

import json

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

BASE_URL = 'http://example.com'
MANIFEST = {'permissions': ['webRequest', 'webRequestBlocking', '*://*/*']}


class ViewSourceStreamFilterTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/dummy': (200, {}, b'ok'),
        '/redir': (303, {'Location': f'{BASE_URL}/dummy'}, b''),
    }

    def check_view_source(self, view_source_url):
        extension = self.load_extension(
            manifest=MANIFEST,
            background=JS(r'''function background(BASE_URL) {
    browser.webRequest.onBeforeRequest.addListener(
      details => {
        browser.test.assertEq(`${BASE_URL}/dummy`, details.url, "expected URL");
        browser.test.assertEq("main_frame", details.type, "details.type");

        let filter = browser.webRequest.filterResponseData(details.requestId);
        filter.onstart = () => {
          filter.write(new TextEncoder().encode("PREFIX_"));
        };
        filter.ondata = event => {
          filter.write(event.data);
        };
        filter.onstop = () => {
          filter.write(new TextEncoder().encode("_SUFFIX"));
          filter.disconnect();
          browser.test.notifyPass("filter_end");
        };
        filter.onerror = () => {
          browser.test.fail(`Unexpected error: ${filter.error}`);
          browser.test.notifyFail("filter_end");
        };
      },
      { urls: ["*://*/dummy"] },
      ["blocking"]
    );
    browser.webRequest.onBeforeRequest.addListener(
      details => {
        browser.test.assertEq(`${BASE_URL}/redir`, details.url, "Got redirect");

        let filter = browser.webRequest.filterResponseData(details.requestId);
        filter.onstop = () => {
          filter.disconnect();
          browser.test.fail("Unexpected onstop for redirect");
          browser.test.sendMessage("redirect_done");
        };
        filter.onerror = () => {
          browser.test.assertEq(
            // TODO bug 1683862: must be "Channel redirected", but it is not
            // because document requests are handled differently compared to
            // other requests, see the comment at the top of
            // test_ext_webRequest_redirect_StreamFilter.js.
            "Invalid request ID",
            filter.error,
            "Expected error in filter.onerror"
          );
          browser.test.sendMessage("redirect_done");
        };
      },
      { urls: ["*://*/redir"] },
      ["blocking"]
    );
  }''', json.dumps(BASE_URL)))
        extension.startup()
        page = self.browser.new_tab(view_source_url)
        if '/redir' in view_source_url:
            extension.await_message('redirect_done')
        extension.await_finish('filter_end')
        page.wait_loaded(view_source_url)
        # Chromium's view-source page has more text than the source.
        self.is_(page.eval("document.querySelector('.line-content').textContent"),
                 'PREFIX_ok_SUFFIX', 'view-source response body')
        self.browser.close_target(page)
        extension.unload()

    def test_01_StreamFilter_viewsource(self):
        self.check_view_source(f'view-source:{BASE_URL}/dummy')

    def test_02_StreamFilter_viewsource_redirect_target(self):
        self.check_view_source(f'view-source:{BASE_URL}/redir')

    # Sanity check: nothing bad happens if the underlying response is aborted.
    def test_03_StreamFilter_viewsource_cancel(self):
        extension = self.load_extension(
            manifest=MANIFEST,
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        details => {
          let filter = browser.webRequest.filterResponseData(details.requestId);
          filter.onstart = () => {
            filter.disconnect();
            browser.test.fail("Unexpected filter.onstart");
            browser.test.notifyFail("filter_end");
          };
          filter.onerror = () => {
            browser.test.assertEq("Invalid request ID", filter.error, "Error?");
            browser.test.notifyPass("filter_end");
          };
        },
        { urls: ["*://*/dummy"] },
        ["blocking"]
      );
      browser.webRequest.onHeadersReceived.addListener(
        () => {
          browser.test.log("Intentionally canceling view-source request");
          return { cancel: true };
        },
        { urls: ["*://*/dummy"] },
        ["blocking"]
      );
    }'''))
        extension.startup()
        page = self.browser.new_tab(f'{BASE_URL}/dummy')
        extension.await_finish('filter_end')
        # Firefox keeps an empty page; Chromium shows its page for a blocked
        # request.
        wait_for(lambda: 'ERR_BLOCKED_BY_CLIENT' in (page.eval(
            'document.documentElement.textContent') or ''), what="the blocked request's page")
        self.browser.close_target(page)
        extension.unload()
