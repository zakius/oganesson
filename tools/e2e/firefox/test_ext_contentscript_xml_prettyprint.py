"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_xml_prettyprint.js.

The add-on's code is Firefox's, as it is. The page to look for is Chromium's
XML viewer, which has a style element of its own, in place of Firefox's shadow
root."""

from extension_test_utils import JS, FirefoxTest


class ContentScriptXmlPrettyPrintTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/test.xml': (200, {'Content-Type': 'text/xml; charset=utf-8'},
                            b'<?xml version="1.0" encoding="UTF-8"?>\n<note></note>')}

    def test_content_script_on_xml_prettyprinted_document(self):
        extension = self.load_extension(
            manifest={'content_scripts': [{
                'matches': ['<all_urls>'],
                'js': ['start.js'],
                'run_at': 'document_start',
            }]},
            files={'start.js': JS('''async function () {
        const el = document.createElement("ext-el");
        document.documentElement.append(el);
        if (document.readyState !== "complete") {
          await new Promise(resolve => {
            document.addEventListener("DOMContentLoaded", resolve, {
              once: true,
            });
          });
        }
        browser.test.sendMessage("content-script-done");
      }''')})
        extension.startup()
        page = self.open_tab('http://example.com/test.xml')
        extension.await_message('content-script-done')
        self.assertTrue(page.eval('!!document.querySelector("#xml-viewer-style")'),
                        'The XML file is still pretty printed')
        self.browser.close_target(page)
        extension.unload()
