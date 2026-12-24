"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_webRequest_filtering.js.

Firefox's test uses Gecko's WebRequest module; here an add-on has its three
listeners, and gives the test the lists of URLs. An add-on's filter must have
`urls`, so the test of `types` has <all_urls> with it. The server's answers
aren't cached, instead of Firefox's clearResourceCache()."""

import json

from extension_test_utils import JS, FirefoxTest

BASE = 'http://example.com/data/'
# The two slashes are Firefox's.
URL = f'{BASE}/file_WebRequest_page2.html'
STYLES = [f'{BASE}/file_style_{name}.css' for name in ('bad', 'good', 'redirect')]


class WebRequestFilteringTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        URL.removeprefix('http://example.com'): (200, {'Content-Type': 'text/html'}, b'''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
<link rel="stylesheet" href="file_style_good.css">
<link rel="stylesheet" href="file_style_bad.css">
<link rel="stylesheet" href="file_style_redirect.css">
</head>
<body>

<div class="test">Sample text</div>

<img id="img_good" src="file_image_good.png">
<img id="img_bad" src="file_image_bad.png">
<img id="img_redirect" src="file_image_redirect.png">

<script src="file_script_good.js"></script>
<script src="file_script_bad.js"></script>
<script src="file_script_redirect.js"></script>

<script src="nonexistent_script_url.js"></script>

</body>
</html>
'''),
        **{url.removeprefix('http://example.com'):
           (200, {'Content-Type': 'text/css', 'Cache-Control': 'no-store'},
            b'#test {\n  color: red;\n}\n') for url in STYLES},
    }

    def check_filter(self, listener_filter, expected_urls):
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', 'webRequestBlocking', '<all_urls>']},
            background=JS(r'''function background(BASE, filter) {
      let requested = [];
      let sendHeaders = [];
      let completed = [];

      function listener(urls) {
        return details => {
          if (details.url.startsWith(BASE)) {
            urls.push(details.url);
          }
        };
      }
      browser.webRequest.onBeforeRequest.addListener(listener(requested), filter, ["blocking"]);
      browser.webRequest.onBeforeSendHeaders.addListener(listener(sendHeaders), filter, [
        "blocking",
      ]);
      browser.webRequest.onResponseStarted.addListener(listener(completed), filter);

      browser.test.onMessage.addListener(() => {
        browser.test.sendMessage("urls", { requested, sendHeaders, completed });
      });
    }''', json.dumps(BASE), json.dumps(listener_filter)))
        extension.startup()

        content_page = self.open_tab(URL)
        extension.send_message('get-urls')
        for kind, urls in extension.await_message('urls').items():
            self.is_(sorted(set(urls)), expected_urls, f'{kind} URLs correct')
        self.browser.close_target(content_page)
        extension.unload()

    def test_01_filter_urls(self):
        self.check_filter({'urls': ['*://*/*_style_*']}, STYLES)

    def test_02_filter_types(self):
        self.check_filter({'urls': ['<all_urls>'], 'types': ['stylesheet']}, STYLES)

    # Adding windowId or tabId excludes requests that don't match.
    # test_ext_webrequest_filter.py has requests that do.

    def test_03_filter_windowId(self):
        self.check_filter({'urls': ['*://*/*_style_*'], 'windowId': 0}, [])

    def test_04_filter_tabId(self):
        self.check_filter({'urls': ['*://*/*_style_*'], 'tabId': 0}, [])
