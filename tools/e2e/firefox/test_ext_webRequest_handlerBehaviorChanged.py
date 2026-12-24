"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_handlerBehaviorChanged.js.

The add-ons' code is Firefox's, as it is. The page also names an empty icon,
so that the tab requests no favicon. Left out: Firefox's console warning when
an add-on calls handlerBehaviorChanged() more than 20 times. Chromium warns on
chrome://extensions instead; the port checks that the 21st call still
resolves."""

from extension_test_utils import JS, FirefoxTest

# The two slashes are Firefox's.
BASE = 'http://example.com/data/'
TEST_URL = f'{BASE}/file_webRequest_handlerBehaviorChanged.html'
JS_URL = f'{BASE}/file_webRequest_handlerBehaviorChanged.js'
CSS_URL = f'{BASE}/file_webRequest_handlerBehaviorChanged.css'
PNG_URL = f'{BASE}/file_webRequest_handlerBehaviorChanged.png'
CACHED = {'Cache-Control': 'max-age=600'}


def path(url):
    return url.removeprefix('http://example.com')


class WebRequestHandlerBehaviorChangedTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        path(TEST_URL): (200, {'Content-Type': 'text/html'}, b'''<!DOCTYPE html>
<html>
  <head>
    <meta charset="utf-8">
    <title>Test webRequest handlerBehaviorChanged behavior</title>
    <link rel="icon" href="data:,">
    <link rel="stylesheet" href="file_webRequest_handlerBehaviorChanged.css">
  </head>
  <body>
    <script src="file_webRequest_handlerBehaviorChanged.js"></script>
    <img src="file_webRequest_handlerBehaviorChanged.png">
  </body>
</html>
'''),
        path(JS_URL): (200, {'Content-Type': 'text/javascript', **CACHED}, b'''"use strict";

document.body.append("file_webRequest_handlerBehaviorChanged.js loaded");
'''),
        path(CSS_URL): (200, {'Content-Type': 'text/css', **CACHED}, b'''body::after {
  content: "file_webRequest_handlerBehaviorChanged.css loaded";
  display: block;
}
'''),
        path(PNG_URL): (200, {'Content-Type': 'image/png', **CACHED}, b''),
    }

    def test_01_handlerBehaviorChanged_onBeforeRequest(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['webRequest', 'webRequestBlocking', 'http://example.com/*'],
            },
            background=JS(r'''() => {
      const logs = [];

      browser.webRequest.handlerBehaviorChanged().then(() => {
        browser.webRequest.onBeforeRequest.addListener(
          details => {
            logs.push(details.url);
            if (logs.length == 4) {
              browser.test.sendMessage("logs", logs);
            } else if (logs.length > 4) {
              browser.test.fail(`Unexpected request: ${details.url}`);
            }
          },
          {
            urls: [
              "http://example.com/*file_webRequest_handlerBehaviorChanged*",
            ],
          }
        );

        browser.test.sendMessage("ready");
      });
    }'''))
        content_page = self.open_tab(TEST_URL)
        extension.startup()
        extension.await_message('ready')

        self.load_url(content_page, TEST_URL)
        logs = extension.await_message('logs')
        self.is_(sorted(logs), [CSS_URL, TEST_URL, JS_URL, PNG_URL],
                 'If the extension clears the cache, all requests should be triggered')

        self.browser.close_target(content_page)
        extension.unload()

    def test_02_handlerBehaviorChanged_callback(self):
        extension = self.load_extension(
            manifest={'permissions': ['webRequest']},
            background=JS(r'''() => {
      browser.webRequest.handlerBehaviorChanged(result => {
        browser.test.assertEq(
          result,
          undefined,
          "handlerBehaviorChanged should call callback with undefined"
        );
        browser.test.sendMessage("done");
      });
    }'''))
        extension.startup()
        extension.await_message('done')
        extension.unload()

    def test_03_handlerBehaviorChanged_promise(self):
        extension = self.load_extension(
            manifest={'permissions': ['webRequest']},
            background=JS(r'''() => {
      browser.webRequest.handlerBehaviorChanged().then(result => {
        browser.test.assertEq(
          result,
          undefined,
          "handlerBehaviorChanged should resolve the promise with undefined"
        );
        browser.test.sendMessage("done");
      });
    }'''))
        extension.startup()
        extension.await_message('done')
        extension.unload()

    def test_04_handlerBehaviorChanged_limit(self):
        extension = self.load_extension(
            manifest={'permissions': ['webRequest']},
            background=JS(r'''() => {
      browser.test.onMessage.addListener((msg, count) => {
        browser.test.assertEq(msg, `call handlerBehaviorChanged`);
        const promises = [];
        for (let i = 0; i < count; i++) {
          promises.push(browser.webRequest.handlerBehaviorChanged());
        }
        Promise.all(promises).then(() => {
          browser.test.sendMessage("done");
        });
      });
    }'''))
        extension.startup()
        for count in (20, 1):
            extension.send_message('call handlerBehaviorChanged', count)
            extension.await_message('done')
        extension.unload()
