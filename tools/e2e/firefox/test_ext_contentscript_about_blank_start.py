"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_about_blank_start.js.

The add-ons' code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest


class ContentScriptAboutBlankStartTest(FirefoxTest):

    def run_in_about_blank(self, content_scripts, files):
        extension = self.load_extension(
            manifest={'content_scripts': [
                {'matches': ['<all_urls>'], 'match_about_blank': True, **script}
                for script in content_scripts]},
            files=files)
        extension.startup()
        page = self.open_tab('about:blank')
        extension.await_message('content-script-done')
        self.browser.close_target(page)
        extension.unload()

    def test_content_script_at_document_start(self):
        self.run_in_about_blank(
            [{'js': ['start.js'], 'run_at': 'document_start'}],
            {'start.js': JS('''function () {
        browser.test.sendMessage("content-script-done");
      }''')})

    def test_content_style_at_document_start(self):
        self.run_in_about_blank(
            [{'css': ['start.css'], 'run_at': 'document_start'},
             {'js': ['end.js'], 'run_at': 'document_end'}],
            {
                'start.css': 'body { background: red; }',
                'end.js': JS('''function () {
        let style = window.getComputedStyle(document.body);
        browser.test.assertEq(
          "rgb(255, 0, 0)",
          style.backgroundColor,
          "document_start style should have been applied"
        );
        browser.test.sendMessage("content-script-done");
      }'''),
            })
