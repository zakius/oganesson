"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_optionsPage_activity.js.

The add-on's code is Firefox's, as it is. A browser element's
docShellIsActive is the options page's document.visibilityState: the page is
hidden once its tab is in the background, and until chrome://extensions has
opened its dialog, which waits for the loaded page's size. Left out: ownerDocument.hidden of
about:addons, which is a page of Firefox's own.
"""

from extension_test_utils import FirefoxTest
from firefox.head_options_ui import BACKGROUND, OPTIONS_HTML, OPTIONS_SCRIPT, options_page
from harness import wait_for


class OptionsPageActivityTest(FirefoxTest):

    def test_options_activity(self):
        extension = self.load_extension(
            use_addon_manager='temporary',
            manifest={
                'options_ui': {
                    'page': 'options.html',
                },
            },
            files={
                'options.html': OPTIONS_HTML % 'https://example.com/options-page-link',
                'options.js': OPTIONS_SCRIPT,
            },
            background=BACKGROUND)

        extensions_tab = self.open_tab('chrome://extensions')
        extension.startup()
        extension.await_message('options-page:loaded')

        page = options_page(self, extension)
        wait_for(lambda: page.eval('document.visibilityState') == 'visible',
                 what="the options page to be active since we're in the foreground")

        blank_tab = self.open_tab('about:blank')
        wait_for(lambda: page.eval('document.visibilityState') == 'hidden',
                 what='the options page to become inactive since parent was backgrounded')

        page.close()
        self.browser.close_target(blank_tab)
        self.browser.close_target(extensions_tab)
        extension.unload()
