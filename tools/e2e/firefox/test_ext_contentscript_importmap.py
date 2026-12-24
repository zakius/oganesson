"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_importmap.js.

The add-on's code is Firefox's, with Chromium's text of the error."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import html

IMPORT_MAP = '''
  <script type="importmap">
  {
    "imports": {
      "simple": "./simple.js",
      "simple2": "./simple2.js"
    }
  }
  </script>'''


class ContentScriptImportMapTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/importmap.html': html(f'<!DOCTYPE html><html><meta charset=utf-8><body>{IMPORT_MAP}</body></html>'),
        '/simple2.js': (200, {'Content-Type': 'text/javascript'}, b'export let foo = 2;'),
    }

    def test_import_maps_not_supported(self):
        extension = self.load_extension(
            manifest={'content_scripts': [{
                'matches': ['http://example.com/importmap.html'],
                'js': ['main.js'],
            }]},
            files={
                'main.js': JS('''async () => {
        // Content scripts shouldn't be able to use the bare specifier from
        // the import map.
        await browser.test.assertRejects(
          import("simple"),
          /Failed to resolve module specifier 'simple'/,
          `should reject import("simple")`
        );

        browser.test.sendMessage("done");
      }'''),
                # Inline scripts aren't allowed in the add-on's own page, so
                # its import map does nothing.
                'page.html': f'<!DOCTYPE html><html><meta charset=utf-8><body>{IMPORT_MAP}'
                             '<script src="page.js"></script></body></html>',
                'page.js': JS('''async () => {
        await browser.test.assertRejects(
          import("simple"),
          /Failed to resolve module specifier 'simple'/,
          `should reject import("simple")`
        );
        browser.test.sendMessage("page-done");
      }'''),
            })
        extension.startup()
        page = self.open_tab('http://example.com/importmap.html')
        extension.await_message('done')
        self.assertEqual(page.eval('import("simple2").then(mod => mod.foo)'), 2,
                         'Import maps should work for documents')

        extension_page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        extension.await_message('page-done')
        self.assertNotIn('/simple.js', self.server.requests)
        self.browser.close_target(extension_page)
        extension.unload()
        self.browser.close_target(page)
