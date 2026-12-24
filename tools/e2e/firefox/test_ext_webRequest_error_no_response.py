"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_error_no_response.js.

The add-on's code is Firefox's, as it is. The error for a server that closes
the connection without a response is NS_ERROR_NET_RESET here, the name Firefox
itself has for it with any method but the test's PUT; Firefox's
NS_ERROR_NET_ON_RECEIVING_FROM comes from a fallback for a case that its HTTP
code ends without an error."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_webrequest import no_response, serve_no_response

BASE_URL = 'http://example.com'


class WebRequestErrorNoResponseTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/put-target': no_response}

    def test_01_error_occurred_no_response(self):
        serve_no_response(self.server)
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', f'{BASE_URL}/']},
            background=JS(r'''function background() {
      browser.webRequest.onErrorOccurred.addListener(
        details => browser.test.sendMessage("error-occurred", details),
        { urls: ["<all_urls>"] }
      );
      browser.test.onMessage.addListener(async url => {
        try {
          await fetch(url, { method: "PUT", body: "test" });
        } catch (e) {
          // Expected: server closes without sending a response.
        }
      });
    }'''))
        extension.startup()

        extension.send_message(f'{BASE_URL}/put-target')

        details = extension.await_message('error-occurred')
        self.is_(details['url'], f'{BASE_URL}/put-target',
                 'onErrorOccurred fires for the right URL')
        self.is_(details['error'], 'NS_ERROR_NET_RESET',
                 'onErrorOccurred carries the expected error')
        extension.unload()
