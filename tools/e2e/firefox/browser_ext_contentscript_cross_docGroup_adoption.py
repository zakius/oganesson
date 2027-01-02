"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_contentscript_cross_docGroup_adoption.js.

Firefox enables extensions.content_web_accessible.enabled. The iframe is
web accessible here too. Chromium gives the content script no document for
a cross-origin frame, so report that failure at the point of access.

It fails, and that difference stays (zakius/dubna#534). The frame's page runs in
the add-on's process, and the script in the website's. To reach the document the
script would need the add-on's page in the website's process, where a page that
has broken out of V8 could take over the add-on."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import DUMMY


class ContentScriptCrossDocGroupAdoptionTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/': DUMMY}

    def test_cross_doc_group_adoption(self):
        tab = self.open_tab('http://example.com/')
        extension = self.load_extension(
            manifest={
                'content_scripts': [{'matches': ['http://example.com/'], 'js': ['content-script.js']}],
                'web_accessible_resources': ['current.html'],
            },
            files={
                'current.html': '<html>data</html>',
                'content-script.js': JS('''function () {
        let iframe = document.createElement("iframe");
        iframe.src = browser.runtime.getURL("current.html");
        document.body.appendChild(iframe);

        iframe.addEventListener(
          "load",
          () => {
            let parser = new DOMParser();
            let bold = parser.parseFromString(
              "<b>NodeAdopted</b>",
              "text/html"
            );
            let doc = iframe.contentDocument;
            if (!doc) {
              browser.test.notifyFail("No access to iframe.contentDocument");
              return;
            }

            let node = document.adoptNode(bold.documentElement);
            doc.replaceChild(node, doc.documentElement);

            const expected =
              "<html><head></head><body><b>NodeAdopted</b></body></html>";
            browser.test.assertEq(expected, doc.documentElement.outerHTML);

            browser.test.notifyPass("nodeAdopted");
          },
          { once: true }
        );
      }'''),
            })
        extension.startup()
        extension.await_finish('nodeAdopted')
        extension.unload()
        self.browser.close_target(tab)
