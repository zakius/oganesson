"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_scriptCreated.js.

The add-on's code is Firefox's, as it is. Its page's event that clears
Firefox's script cache does nothing here."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import data_routes


class ContentScriptScriptCreatedTest(FirefoxTest):
    routes = data_routes('file_document_write.html')

    def test_contentscript_script_created(self):
        """document_start content scripts don't block script-created parsers."""
        extension = self.load_extension(
            manifest={'content_scripts': [{
                'matches': ['http://*/*/file_document_write.html'],
                'js': ['content_script.js'],
                'run_at': 'document_start',
                'match_about_blank': True,
                'all_frames': True,
            }]},
            files={'content_script.js': JS('''function () {
        if (window === top) {
          addEventListener(
            "message",
            msg => {
              browser.test.assertEq(
                "ok",
                msg.data,
                "document.write() succeeded"
              );
              browser.test.sendMessage("content-script-done");
            },
            { once: true }
          );
        }
      }''')})
        extension.startup()
        page = self.open_tab(self.server.url('/data/file_document_write.html', host='localhost'))
        extension.await_message('content-script-done')
        self.browser.close_target(page)
        extension.unload()
