"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_requestSize.js.

The add-on's code is Firefox's, as it is, but for the browser.test.log() of each
size. Its page names an empty icon, so that the tab requests no favicon."""

from extension_test_utils import JS, FirefoxTest


class WebRequestRequestSizeTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/dummy': (200, {'Content-Type': 'text/html'},
                   b'<!DOCTYPE html><link rel="icon" href="data:,"><p>' + b'dummy ' * 20),
    }

    def test_01_request_response_size(self):
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', '<all_urls>']},
            background=JS(r'''async function background() {
    browser.webRequest.onBeforeSendHeaders.addListener(
      async details => {
        browser.test.assertTrue(details.requestSize == 0, "no requestSize");
        browser.test.assertTrue(details.responseSize == 0, "no responseSize");
        browser.test.sendMessage("check");
      },
      { urls: ["*://*/*"] }
    );

    browser.webRequest.onCompleted.addListener(
      async details => {
        browser.test.assertTrue(details.requestSize > 100, "have requestSize");
        browser.test.assertTrue(
          details.responseSize > 100,
          "have responseSize"
        );
        browser.test.sendMessage("done");
      },
      { urls: ["*://*/*"] }
    );
  }'''))
        extension.startup()

        content_page = self.open_tab('http://example.com/dummy')
        extension.await_message('check')
        extension.await_message('done')
        self.browser.close_target(content_page)
        extension.unload()
