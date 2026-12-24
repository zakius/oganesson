"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_adoptedStyleSheets.js.

The content scripts are Firefox's, as they are. Left out, with
window.eval() and Xray wrappers (dubna#100):
test_document_adoptedStyleSheets_visibility and
test_adoptedStyleSheets_protected_by_xrays.
"""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import DUMMY


class ContentScriptAdoptedStyleSheetsTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/dummy': DUMMY}

    def run_content_script(self, content_script):
        extension = self.load_extension(
            manifest={'content_scripts': [{
                'js': ['contentscript.js'],
                'run_at': 'document_end',
                'matches': ['*://example.com/dummy'],
            }]},
            files={'contentscript.js': JS('''async function runContentScript(contentScriptFn) {
    try {
      await contentScriptFn();
    } catch (e) {
      browser.test.fail(`Unexpected error: ${e}`);
    }
    browser.test.sendMessage("done");
  }''', content_script)})
        extension.startup()
        page = self.open_tab('http://example.com/dummy')
        extension.await_message('done')
        self.browser.close_target(page)
        extension.unload()

    def test_document_assign_array(self):
        self.run_content_script('''async () => {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync("body { color: pink; }");
    document.adoptedStyleSheets = [sheet];

    browser.test.assertEq(
      "rgb(255, 192, 203)",
      getComputedStyle(document.body).color,
      "Style applied through array assignment to adoptedStyleSheets"
    );
  }''')

    def test_document_push_sheet(self):
        self.run_content_script('''async () => {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync("body { color: pink; }");
    document.adoptedStyleSheets.push(sheet);

    browser.test.assertEq(
      "rgb(255, 192, 203)",
      getComputedStyle(document.body).color,
      "Style applied through document.adoptedStyleSheets.push(sheet)"
    );
  }''')

    def test_document_assign_index(self):
        self.run_content_script('''async () => {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync("body { color: pink; }");
    document.adoptedStyleSheets[0] = sheet;

    browser.test.assertEq(
      "rgb(255, 192, 203)",
      getComputedStyle(document.body).color,
      "Style applied through document.adoptedStyleSheets[0] = sheet"
    );
  }''')

    def test_shadow_root(self):
        self.run_content_script('''async () => {
    const host = document.createElement("div");
    document.body.append(host);
    const shadowRoot = host.attachShadow({ mode: "closed" });

    const sheet = new CSSStyleSheet();
    sheet.replaceSync(":host { color: pink; }");
    shadowRoot.adoptedStyleSheets = [sheet];

    browser.test.assertEq(
      "rgb(255, 192, 203)",
      getComputedStyle(host).color,
      "Style applied on shadowRoot.adoptedStyleSheets"
    );
  }''')
