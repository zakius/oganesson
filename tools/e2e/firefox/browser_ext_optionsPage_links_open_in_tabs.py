"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_optionsPage_links_open_in_tabs.js.

The add-on's code is Firefox's, as it is. example.com is a local server, which
speaks plain HTTP, so the link is an http: one.
"""

from extension_test_utils import FirefoxTest
from firefox.head_options_ui import BACKGROUND, OPTIONS_HTML, OPTIONS_SCRIPT, options_page
from harness import wait_for

LINK = 'http://example.com/options-page-link'


class OptionsPageLinksTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/options-page-link': (200, {'Content-Type': 'text/html'},
                                     b'<!DOCTYPE html><title>link</title>')}

    def test_options_links(self):
        extension = self.load_extension(
            use_addon_manager='temporary',
            manifest={
                'options_ui': {
                    'page': 'options.html',
                },
            },
            files={
                'options.html': OPTIONS_HTML % LINK,
                'options.js': OPTIONS_SCRIPT,
            },
            background=BACKGROUND)

        extensions_tab = self.open_tab('chrome://extensions')
        extension.startup()
        extension.await_message('options-page:loaded')

        page = options_page(self, extension)
        page.eval('document.querySelector("a").click()')
        # Expect a new tab to be opened when a link is clicked in the
        # options page embedded inside chrome://extensions.
        wait_for(lambda: any(t['type'] == 'page' and t['url'] == LINK
                             for t in self.browser.targets()),
                 what='a new tab on the expected url')
        page.close()

        self.browser.close_target(self.browser.page(LINK))
        self.browser.close_target(extensions_tab)
        extension.unload()
