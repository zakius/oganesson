"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_css_origin.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import html


class ContentScriptCssOriginTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/': html('')}

    def test_content_script_css_origin(self):
        def style(n, **origin):
            return {'matches': ['http://example.com/'], 'css': [f'style-{n}.css'],
                    'run_at': 'document_start', **origin}

        colours = ('black', 'yellow', 'orange', 'red', 'purple', 'blue')
        extension = self.load_extension(
            manifest={'content_scripts': [
                style(0),
                style(1, css_origin='author'),
                style(2, css_origin='AUTHOR'),
                style(3, css_origin='authoR'),
                style(4, css_origin='user'),
                style(5, css_origin='USER'),
                {'matches': ['http://example.com/'], 'js': ['end.js'], 'run_at': 'document_end'},
            ]},
            files={
                **{f'style-{n}.css': f'body {{ background: {colour}; }}'
                   for n, colour in enumerate(colours)},
                'end.js': JS('''function () {
        let style = window.getComputedStyle(document.body);
        browser.test.assertEq(
          "rgb(255, 0, 0)",
          style.backgroundColor,
          "style-3.css with last-defined author origin takes precendence over users"
        );
        browser.test.sendMessage("content-script-done");
      }'''),
            })
        extension.startup()
        page = self.open_tab('http://example.com/')
        extension.await_message('content-script-done')
        self.browser.close_target(page)
        extension.unload()
