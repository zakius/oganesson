"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_error_after_redirect.js.

The add-on's code is Firefox's, as it is. For the error's name see
test_ext_webRequest_error_no_response.py."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_webrequest import no_response, serve_no_response

BASE_URL = 'http://example.com'


class WebRequestErrorAfterRedirectTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        # 307 preserves the PUT method through the redirect (302 would change
        # it to GET).
        '/start-307': (307, {'Location': f'{BASE_URL}/put-redirect-target'}, b''),
        '/put-redirect-target': no_response,
    }

    def test_01_error_occurred_after_redirect(self):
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
        extension.send_message(f'{BASE_URL}/start-307')

        details = extension.await_message('error-occurred')
        self.is_(details['url'], f'{BASE_URL}/put-redirect-target',
                 'onErrorOccurred fires for redirect target, not original URL')
        self.is_(details['error'], 'NS_ERROR_NET_RESET',
                 'the expected error after redirect')
        extension.unload()
