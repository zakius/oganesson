"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_from_extension_page.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest


class WebRequestFromExtensionPageTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/HELLO': (200, {'Content-Type': 'text/plain'}, b'BYE')}

    def test_01_request_from_extension_page(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['http://example.com/', 'webRequest', 'webRequestBlocking'],
            },
            files={
                'tab.html': '<!DOCTYPE html><script src="tab.js"></script>',
                'tab.js': JS(r'''async function () {
        browser.webRequest.onHeadersReceived.addListener(
          details => {
            let { responseHeaders } = details;
            responseHeaders.push({
              name: "X-Added-by-Test",
              value: "TheValue",
            });
            return { responseHeaders };
          },
          {
            urls: ["http://example.com/HELLO"],
          },
          ["blocking", "responseHeaders"]
        );

        // Ensure that listener is registered (workaround for bug 1300234).
        await browser.runtime.getPlatformInfo();

        let response = await fetch("http://example.com/HELLO");
        browser.test.assertEq(
          "TheValue",
          response.headers.get("X-added-by-test"),
          "expected response header from webRequest listener"
        );
        browser.test.assertEq(
          await response.text(),
          "BYE",
          "Expected response from server"
        );
        browser.test.sendMessage("done");
      }'''),
            })
        extension.startup()
        content_page = self.open_tab(f'chrome-extension://{extension.id}/tab.html')
        extension.await_message('done')
        self.browser.close_target(content_page)
        extension.unload()
