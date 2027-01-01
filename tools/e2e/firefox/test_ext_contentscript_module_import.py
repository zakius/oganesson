"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_module_import.js.

The errors have Chromium's text. Left out:
- test_disallowed_import: a Manifest V2 content script may import a data:,
  blob: or http: module in Chromium.
- test_import_non_web_accessible_strict: it sets a pref that Firefox leaves off,
  which keeps a Manifest V2 content script from importing a file that isn't in
  web_accessible_resources. The page's part of it is in the non_strict test.
- Imports of the page that the content script starts with window.eval() and
  exportFunction() (dubna#100). The page starts them itself here.
"""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import DUMMY, HTML

MODULE1 = '''
  import {foo} from "./module2.js";
  export let bar = foo;

  let count = 0;

  export function counter () { return count++; }
'''
MODULE2 = 'export let foo = 2;'


class ContentScriptModuleImportTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/dummy': DUMMY,
        '/sandbox.html': (200, {**HTML, 'Content-Security-Policy': 'sandbox allow-same-origin;'},
                          b'<!DOCTYPE html><html> </html>'),
    }

    def start(self, main, path='/dummy', **manifest):
        extension = self.load_extension(
            manifest={
                'content_scripts': [{'matches': [f'http://example.com{path}'], 'js': ['main.js']}],
                **manifest,
            },
            files={'main.js': main, 'module1.js': MODULE1, 'module2.js': MODULE2})
        extension.startup()
        return extension, self.open_tab(f'http://example.com{path}')

    def end(self, extension, page):
        extension.unload()
        self.browser.close_target(page)

    def assert_page_cannot_import(self, extension, page, *files):
        for file in files:
            url = f'moz-extension://{extension.id}/{file}'
            self.assertIn('Failed to fetch dynamically imported module',
                          page.eval(f'import("{url}").then(() => "", e => e.message)'),
                          'Cannot import script that is not web-accessible')

    def check_modules_in_page(self, extension, page):
        base = f'moz-extension://{extension.id}'
        self.assertEqual(page.eval(f'import("{base}/module1.js").then('
                                   'mod => [mod.bar, mod.counter(), mod.counter()])'),
                         [2, 0, 1], 'Counter should be fresh')
        self.assertEqual(page.eval(f'import("{base}/module2.js").then(mod => mod.foo)'), 2)

    def test_import_in_sandboxed_document(self):
        """The document's CSP shouldn't restrict the extension."""
        extension, page = self.start(JS('''async function () {
        try {
          let mod = await import(browser.runtime.getURL("module2.js"));
          browser.test.assertEq(mod.foo, 2);
        } catch (e) {
          browser.test.assertTrue(false, `Threw while importing module: ${e}`);
        }

        browser.test.sendMessage("done");
      }'''), path='/sandbox.html')
        extension.await_message('done')
        self.end(extension, page)

    def test_import_non_web_accessible_non_strict(self):
        extension, page = self.start(JS('''async function () {
          try {
            let mod = await import(browser.runtime.getURL("module1.js"));
            browser.test.assertEq(mod.bar, 2);
            browser.test.assertEq(mod.counter(), 0);
          } catch (e) {
            browser.test.assertTrue(
              false,
              `Threw while importing module: ${e}`
            );
          }

          browser.test.sendMessage("done");
        }'''))
        extension.await_message('done')
        # Web page can not import non-web-accessible files, even after the content script did.
        self.assert_page_cannot_import(extension, page, 'main.js', 'module1.js', 'module2.js')
        self.end(extension, page)

    def test_import_non_web_accessible_mv3(self):
        extension, page = self.start(JS('''async () => {
          const url = browser.runtime.getURL("module1.js");

          await browser.test.assertRejects(
            import(url),
            /Failed to fetch dynamically imported module/,
            "Cannot import script that is not web-accessible from page context"
          );

          browser.test.sendMessage("done");
        }'''), manifest_version=3)
        extension.await_message('done')
        # Web page can not import non-web-accessible files.
        self.assert_page_cannot_import(extension, page, 'main.js', 'module1.js', 'module2.js')
        self.end(extension, page)

    def test_import_web_accessible(self):
        extension, page = self.start(JS('''async function () {
        let mod = await import(browser.runtime.getURL("module1.js"));
        browser.test.assertEq(mod.bar, 2);
        browser.test.assertEq(mod.counter(), 0);
        browser.test.sendMessage("done");
      }'''), web_accessible_resources=['module1.js', 'module2.js'])
        extension.await_message('done')
        # Web page can import web-accessible files,
        # even after WebExtension imported the same files.
        self.assert_page_cannot_import(extension, page, 'main.js')
        self.check_modules_in_page(extension, page)
        self.end(extension, page)

    def test_import_web_accessible_after_page(self):
        extension, page = self.start(JS('''async () => {
        browser.test.onMessage.addListener(async msg => {
          browser.test.assertEq(msg, "import");

          const url = browser.runtime.getURL("module1.js");
          let mod = await import(url);
          browser.test.assertEq(mod.bar, 2);
          browser.test.assertEq(mod.counter(), 0, "Counter should be fresh");

          browser.test.sendMessage("done");
        });
        browser.test.sendMessage("ready");
      }'''), web_accessible_resources=['module1.js', 'module2.js'])
        extension.await_message('ready')
        # The web page imports the web-accessible files first,
        # when the WebExtension imports the same file, they should
        # not be shared.
        self.assert_page_cannot_import(extension, page, 'main.js')
        self.check_modules_in_page(extension, page)
        extension.send_message('import')
        extension.await_message('done')
        self.assertEqual(page.eval(f'import("moz-extension://{extension.id}/module1.js").then('
                                   'mod => mod.counter())'), 2,
                         'Counter should have been incremented by page')
        self.end(extension, page)
