"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_css.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import FirefoxTest


class ContentScriptCssTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/dummy': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><html></html>')}

    def test_01_content_script_css(self):
        extension = self.load_extension(
            manifest={
                'content_scripts': [
                    {
                        'matches': ['http://example.com/dummy'],
                        'css': ['content.css'],
                        'run_at': 'document_start',
                    },
                ],
            },
            files={
                'content.css': 'body { max-width: 42px; }',
            })

        extension.startup()

        content_page = self.open_tab('http://example.com/dummy')
        task = 'getComputedStyle(document.body).maxWidth'

        self.assertEqual(content_page.eval(task), '42px', 'Stylesheet correctly applied')

        extension.unload()

        self.assertEqual(content_page.eval(task), 'none', 'Stylesheet correctly removed')

        self.browser.close_target(content_page)
