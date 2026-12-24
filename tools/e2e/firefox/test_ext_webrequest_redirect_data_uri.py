"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_webrequest_redirect_data_uri.html.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS
from firefox.head_mochitest import DIR, HTML
from firefox.head_webrequest import WebRequestTest

WIN_URL = f'http://mochi.test:8888{DIR}/file_redirect_data_uri.html'


class WebRequestRedirectDataUriTest(WebRequestTest):
    routes = {
        f'{DIR}/file_redirect_data_uri.html': (200, HTML, b'''<!DOCTYPE HTML>
<html>
<head>
  <title>Bug 1434357: Allow Web Request API to redirect to data: URI</title>
</head>
<body>
  <div id="testdiv">foo</div>
</body>
</html>
'''),
    }

    # We load a *.js file which gets redirected to a data: URI. Since there is
    # no good way to communicate loaded data: URI scripts we use updating a
    # divContainer as a detour to verify the data: URI script has loaded.
    def test_01_webRequest_redirect_data_uri(self):
        extension = self.load_extension(
            manifest={
                'permissions': [
                    'webRequest',
                    'webRequestBlocking',
                    '*://mochi.test/tests/*',
                ],
                'content_scripts': [{
                    'matches': ['*://mochi.test/tests/*/file_redirect_data_uri.html'],
                    'run_at': 'document_end',
                    'js': ['content_script.js'],
                    'all_frames': True,
                }],
            },
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener((details) => {
        if (details.url.includes("dummy_non_existend_file.js")) {
          let redirectUrl =
            "data:text/javascript,document.getElementById('testdiv').textContent='loaded'";
          return {redirectUrl};
        }
      }, {urls: ["*://mochi.test/tests/*"]}, ["blocking"]);
    }'''),
            files={
                'content_script.js': JS(r'''function() {
        let scriptEl = document.createElement("script");
        // please note that dummy_non_existend_file.js file does not really need
        // to exist because we redirect the load within onBeforeRequest().
        scriptEl.src = "dummy_non_existend_file.js";
        document.body.appendChild(scriptEl);

        scriptEl.onload = function() {
          let divContent = document.getElementById("testdiv").textContent;
          browser.test.assertEq(divContent, "loaded",
                                "redirect to data: URI allowed");
          browser.test.sendMessage("finished");
        };
        scriptEl.onerror = function() {
          browser.test.fail("script load failure");
          browser.test.sendMessage("finished");
        };
      }'''),
            })
        extension.startup()
        win = self.open_tab(WIN_URL)
        extension.await_message('finished')
        self.browser.close_target(win)
        extension.unload()
