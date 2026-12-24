"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_webrequest_auth.html.

The add-on's code is Firefox's, as it is. Firefox's two tests check that Gecko
asks each of two kinds of the channel's own login prompts (nsIAuthPromptProvider
and nsIAuthPrompt2) when no add-on answers onAuthRequired. Here that prompt is
the browser's login dialog, so they are one test. Firefox's prompts cancel; the
port logs in, which also shows that the page gets its answer."""

import base64

from extension_test_utils import JS
from firefox.head import log_in
from firefox.head_webrequest import WebRequestTest

REALM = 'auth_nonblocking_forwardAuth'
LOGIN = 'Basic ' + base64.b64encode(b'testuser:testpass').decode()


def authenticate(headers):
    if headers.get('Authorization') == LOGIN:
        return 200, {'Content-Type': 'text/plain'}, b'ok'
    return 401, {'WWW-Authenticate': f'basic realm="{REALM}"'}, b''


class WebRequestAuthTest(WebRequestTest):
    routes = {'/authenticate.sjs': authenticate}

    def test_01_webRequest_auth_nonblocking_forward(self):
        handling_ext = self.load_extension(
            manifest={
                'permissions': [
                    'webRequest',
                    '*://mochi.test/*',
                    'webRequestBlocking',
                ],
            },
            background=JS(r'''function background(result) {
    browser.webRequest.onAuthRequired.addListener((details) => {
      browser.test.succeed(`authHandler.onAuthRequired called with ${details.requestId} ${details.url} result ${JSON.stringify(result)}`);
      browser.test.sendMessage("onAuthRequired");
      return result;
    }, {urls: ["*://mochi.test/*"]}, ["blocking"]);
    browser.webRequest.onCompleted.addListener((details) => {
      browser.test.succeed(`authHandler.onCompleted called with ${details.requestId} ${details.url}`);
      browser.test.sendMessage("onCompleted");
    }, {urls: ["*://mochi.test/*"]});
    browser.webRequest.onErrorOccurred.addListener((details) => {
      browser.test.succeed(`authHandler.onErrorOccurred called with ${details.requestId} ${details.url}`);
      browser.test.sendMessage("onErrorOccurred");
    }, {urls: ["*://mochi.test/*"]});
  }'''))
        handling_ext.startup()

        self.in_page(f'''globalThis.answer = fetch("/authenticate.sjs?realm={REALM}")
            .then(response => response.text()); 0''')
        handling_ext.await_message('onAuthRequired')
        log_in(self, 'testuser', 'testpass')
        self.is_(self.in_page('answer'), 'ok', 'the page got its answer after the login')
        handling_ext.await_message('onCompleted')
        handling_ext.unload()
