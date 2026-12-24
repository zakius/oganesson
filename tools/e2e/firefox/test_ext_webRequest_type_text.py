"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_type_text.js.

The add-ons' code is Firefox's, but that the second one's filter names the
module, as this browser may ask for other files of the type "other".

Firefox has no type of its own for text modules.

Port: a listener for scripts alone must not get the module."""

from extension_test_utils import JS, FirefoxTest

HTML = {'Content-Type': 'text/html'}


class WebRequestTypeTextTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/static-import.html': (200, HTML, b'''
  <!DOCTYPE html>
  <html lang="en">
  <meta charset=utf-8>
  <body>
  <script type="module">
    import text from './test.txt' with { type: 'text' };
  </script>
  </body></html>'''),
        '/dynamic-import.html': (200, HTML, b'''
  <!DOCTYPE html>
  <html lang="en">
  <meta charset=utf-8>
  <body>
  <script type="module">
    import('./test.txt', { with: { type: 'text' } });
  </script>
  </body></html>'''),
        '/test.txt': (200, {'Content-Type': 'text/plain'}, b'hello'),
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
          browser.test.assertEq("other", details.type);
          browser.test.notifyPass("webRequest");
        },
        { urls: ["*://example.com/test.txt"] },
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
          browser.test.assertEq("http://example.com/test.txt", details.url);
          browser.test.assertEq("other", details.type);
          browser.test.notifyPass("webRequest");
        },
        { urls: ["*://example.com/test.txt"], types: ["other"] },
        ["blocking"]
      );
    }''')
        content_page = self.open_tab('http://example.com/dynamic-import.html')
        extension.await_finish('webRequest')
        extension.unload()
        scripts.unload()
        self.browser.close_target(content_page)
