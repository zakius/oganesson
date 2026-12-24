"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_webrequest_redirect_bypass_cors.html.

The add-on's code is Firefox's, as it is. The page shows what it got, and the
port reads that instead of the page's BroadcastChannel."""

from extension_test_utils import JS
from firefox.head_mochitest import DIR, HTML
from firefox.head_webrequest import WebRequestTest
from harness import wait_for

WIN_URL = f'http://mochi.test:8888{DIR}/file_redirect_cors_bypass.html'


class WebRequestRedirectBypassCorsTest(WebRequestTest):
    routes = {
        f'{DIR}/file_redirect_cors_bypass.html': (200, HTML, b'''<!DOCTYPE HTML>
<html>
<head>
  <title>1450965 Skip Cors Check for Early WebExtention Redirects</title>
</head>
<body>
  <pre id="c">
    Fetching ...
  </pre>
  <script>
    "use strict";
    let c = document.querySelector("#c");
    const channel = new BroadcastChannel("test_bus");
    function l(t) { c.innerText += `${t}\n`; }

    fetch("https://example.org/tests/toolkit/components/extensions/test/mochitest/file_cors_blocked.txt")
      .then(r => r.text())
      .then(t => {
        // This Request should have been redirected to /file_sample.txt in
        // onBeforeRequest. So the text should be 'Sample'
        l(`Loaded: ${t}`);
        channel.postMessage(t);
      }).catch(e => {
        // The Redirect Failed, most likly due to a CORS Error
        l(`e`);
        channel.postMessage(e.toString());
      });
  </script>
</body>
</html>
'''),
    }

    # A redirect in onBeforeRequest should not be blocked, even though we do
    # not have the CORS information yet.
    def test_01_webRequest_redirect_cors_bypass(self):
        extension = self.load_extension(
            manifest={
                'permissions': [
                    'webRequest',
                    'webRequestBlocking',
                    '<all_urls>',
                ],
            },
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener((details) => {
        if (details.url.includes("file_cors_blocked.txt")) {
          // File_cors_blocked does not need to exist, because we're redirecting anyway.
          const testPath = "example.org/tests/toolkit/components/extensions/test/mochitest";
          let redirectUrl = `https://${testPath}/file_sample.txt`;

          // If the WebExtion cant bypass CORS, the fetch will throw a CORS-Exception
          // because we do not have the CORS header yet for 'file-cors-blocked.txt'
          return {redirectUrl};
        }
      }, {urls: ["<all_urls>"]}, ["blocking"]);
    }'''))
        extension.startup()
        win = self.open_tab(WIN_URL)
        # In case it's 'Sample' the redirect did happen correctly.
        wait_for(lambda: win.eval('c.innerText.includes("Loaded: Sample")'),
                 what='the fetch() that CORS would block')
        self.browser.close_target(win)
        extension.unload()
