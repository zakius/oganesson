"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_import_attributes.js.

The add-on uses the browser's own text for a rejected import of a text
file. The content script still expects a private JSON import to succeed
and both CSS imports to fail for lack of a window."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import html

CONTENT = r'''async function () {
        try {
          const jsonUrl = browser.runtime.getURL("data.json");
          const data = await import(jsonUrl, { with: { type: "json" } });
          browser.test.assertDeepEq({ name: "test", value: 42 }, data.default);
        } catch (e) {
          browser.test.fail(`JSON module import failed: ${e.message}`);
        }

        const cssUrl = browser.runtime.getURL("styles.css");
        await browser.test.assertRejects(
          import(cssUrl, { with: { type: "css" } }),
          "CSS module scripts not supported when there is no window",
          "CSS module import should fail without window"
        );

        browser.test.sendMessage("content-done");
      }'''

PAGE = JS(r'''async function () {
        try {
          const jsonUrl = browser.runtime.getURL("data.json");
          const data = await import(jsonUrl, { with: { type: "json" } });
          browser.test.assertDeepEq({ name: "test", value: 42 }, data.default);
        } catch (e) {
          browser.test.fail(
            `JSON module import failed in extension page: ${e.message}`
          );
        }

        try {
          const cssUrl = browser.runtime.getURL("styles.css");
          const styles = await import(cssUrl, { with: { type: "css" } });
          browser.test.assertTrue(
            styles.default instanceof CSSStyleSheet,
            "css import returns a CSSStyleSheet"
          );
          browser.test.assertEq(
            "body { color: red; }",
            styles.default.cssRules[0].cssText,
            "Expected style.css content"
          );
        } catch (e) {
          browser.test.fail(
            `CSS module import failed in extension page: ${e.message}`
          );
        }

        const cssUrl = browser.runtime.getURL("styles.txt");
        await browser.test.assertRejects(
          import(cssUrl, { with: { type: "css" } }),
          /Failed to fetch dynamically imported module:.*\/styles.txt/,
          "CSS module import should fail without window"
        );

        browser.test.sendMessage("page-done");
      }''')


class ImportAttributesTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/test.html': html('<!DOCTYPE html><meta charset=utf-8><title>Test synthetic modules</title><body>')}

    def check_modules(self, war):
        manifest = {'content_scripts': [{'matches': ['http://example.com/test.html'], 'js': ['content.js']}]}
        css = 'war_styles.css' if war else 'styles.css'
        files = {
            'data.json': {'name': 'test', 'value': 42},
            css: 'body { color: red; }',
            'content.js': JS(CONTENT.replace('styles.css', css)),
        }
        if war:
            manifest['web_accessible_resources'] = [css]
        else:
            files.update({
                'styles.txt': 'body { color: red; }',
                'page.html': '<!DOCTYPE html><meta charset=utf-8><body><script src="page.js"></script>',
                'page.js': PAGE,
            })
        extension = self.load_extension(manifest=manifest, files=files)
        extension.startup()
        tab = self.open_tab('http://example.com/test.html')
        extension.await_message('content-done')
        self.browser.close_target(tab)
        if not war:
            page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
            extension.await_message('page-done')
            self.browser.close_target(page)
        extension.unload()

    def test_synthetic_modules(self):
        self.check_modules(False)

    def test_synthetic_modules_war(self):
        self.check_modules(True)
