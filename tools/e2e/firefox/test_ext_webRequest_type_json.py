"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_type_json.js.

The add-ons' code is Firefox's, as it is.

Port: a listener for scripts alone must not get the module."""

from extension_test_utils import JS, FirefoxTest

HTML = {'Content-Type': 'text/html'}


class WebRequestTypeJsonTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/static-import.html': (200, HTML, b'''
  <!DOCTYPE html>
  <html lang="en">
  <meta charset=utf-8>
  <body>
  <script type="module">
    import * as json from './test.json' with { type: 'json' };
  </script>
  </body></html>'''),
        '/dynamic-import.html': (200, HTML, b'''
  <!DOCTYPE html>
  <html lang="en">
  <meta charset=utf-8>
  <body>
  <script type="module">
    import('./test.json', { with: { type: 'json' } });
  </script>
  </body></html>'''),
        '/test.json': (200, {'Content-Type': 'application/json'}, b'{ "foo": 123 }'),
    }

    def load(self, background):
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', 'webRequestBlocking', '<all_urls>']},
            background=JS(background))
        extension.startup()
        return extension

    def test_01_static_import(self):
        extension = self.load(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        async details => {
          browser.test.assertEq("json", details.type);
          browser.test.notifyPass("webRequest");
        },
        { urls: ["*://example.com/test.json"] },
        ["blocking"]
      );
    }''')
        content_page = self.open_tab('http://example.com/static-import.html')
        extension.await_finish('webRequest')
        extension.unload()
        self.browser.close_target(content_page)

    def test_02_dynamic_import(self):
        scripts = self.load(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        details => browser.test.fail(`a script: ${details.url}`),
        { urls: ["*://example.com/*"], types: ["script"] }
      );
    }''')
        extension = self.load(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        async details => {
          browser.test.assertEq("http://example.com/test.json", details.url);
          browser.test.assertEq("json", details.type);
          browser.test.notifyPass("webRequest");
        },
        { urls: ["<all_urls>"], types: ["json"] },
        ["blocking"]
      );
    }''')
        content_page = self.open_tab('http://example.com/dynamic-import.html')
        extension.await_finish('webRequest')
        extension.unload()
        scripts.unload()
        self.browser.close_target(content_page)
