"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_devtools_page_incognito.js.

The private windows' tabs are at http://example.com/: Chromium runs no add-on
in the DevTools of its own pages, such as a private window's new tab. The
browser's log leaves out a private window's console, so the test reads the
devtools page's reports through DevTools."""

import json
import time

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_devtools
from harness import Page, wait_for


class DevToolsPageIncognitoTest(FirefoxTest):
    hosts = ('mochi.test', 'example.com')
    routes = head_devtools.ROUTES

    def private_tab(self):
        tab = head.open_private_window(self)
        self.load_url(tab, 'http://example.com/')
        return tab

    def open_toolbox(self, tab, extension):
        """openToolboxForTab(), and the reports of the devtools page in it, if
        the add-on has one there."""
        def frames():
            return [t for t in self.browser.targets() if t['type'] == 'iframe'
                    and t['url'] == f'chrome-extension://{extension.id}/devtools_page.html']

        before = {frame['id'] for frame in frames()}
        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        if extension.incognito_override == 'spanning':
            self.watch(Page(wait_for(
                lambda: next((f for f in frames() if f['id'] not in before), None),
                what='the devtools page')))
            extension.await_message('devtools_page:loaded')
        else:
            # A devtools page that loads all the same fails the test itself.
            time.sleep(2)
            for frame in frames():
                self.watch(Page(frame))
            self.read_reports()
        return toolbox

    def run_incognito(self, incognito_override=None):
        """testIncognito(incognitoOverride)."""
        private_allowed = incognito_override == 'spanning'
        extension = self.load_extension(
            manifest={'devtools_page': 'devtools_page.html'},
            incognito_override=incognito_override,
            files={
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_page.js': JS('''function devtools_page(privateAllowed) {
                  if (!privateAllowed) {
                    browser.test.fail(
                      "Extension devtools_page should not be created on private tabs if not allowed"
                    );
                  }

                  browser.test.sendMessage("devtools_page:loaded");
                }''', json.dumps(private_allowed)),
            })

        existing = self.private_tab()
        extension.startup()
        existing_toolbox = self.open_toolbox(existing, extension)

        new = self.private_tab()
        new_toolbox = self.open_toolbox(new, extension)

        existing_toolbox.close()
        new_toolbox.close()
        for tab in (existing, new):
            head.close_window(self, head.window_of(self, tab))

        extension.unload()

    def test_01_devtools_page_not_allowed(self):
        self.run_incognito()

    def test_02_devtools_page_allowed(self):
        self.run_incognito('spanning')
