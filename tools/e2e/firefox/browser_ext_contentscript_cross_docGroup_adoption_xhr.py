"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_contentscript_cross_docGroup_adoption_xhr.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import html


class ContentScriptCrossDocGroupAdoptionXhrTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/': html('<!DOCTYPE html><title>example.com</title>')}

    def test_cross_doc_group_adoption(self):
        tab = self.open_tab('http://example.com/')
        extension = self.load_extension(
            manifest={
                'content_scripts': [{'matches': ['http://example.com/'], 'js': ['content-script.js']}],
                'web_accessible_resources': ['blank.html'],
            },
            files={
                'blank.html': '<html>data</html>',
                'content-script.js': JS('''function () {
        let xhr = new XMLHttpRequest();
        xhr.responseType = "document";
        xhr.open("GET", browser.runtime.getURL("blank.html"));

        xhr.onload = function () {
          let doc = xhr.response;
          try {
            let node = doc.body.cloneNode(true);
            document.body.appendChild(node);
            browser.test.notifyPass("nodeAdopted");
          } catch (SecurityError) {
            browser.test.assertTrue(
              false,
              "The above node adoption should not fail"
            );
          }
        };
        xhr.send();
      }'''),
            })
        extension.startup()
        extension.await_finish('nodeAdopted')
        extension.unload()
        self.browser.close_target(tab)
