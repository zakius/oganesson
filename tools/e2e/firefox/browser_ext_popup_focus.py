"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_popup_focus.js.

The add-ons' code is Firefox's, as it is. clickPageAction() and
clickBrowserAction() are real clicks on the add-on's buttons in the location
bar and the toolbar, and the popups close by their pages
(head_browserAction.close_browser_action()).
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_browserAction

DUMMY_PATH = '/browser/browser/components/extensions/test/browser/file_dummy.html'
DUMMY_PAGE = f'http://example.com{DUMMY_PATH}'

POPUP_FILES = {
    'popup.html': '''<!DOCTYPE html><html><head><meta charset="utf-8">
        <script src="popup.js"></script>
        </head><body>
        </body></html>
      ''',
    'popup.js': JS('''function () {
        window.addEventListener(
          "focus",
          () => {
            browser.test.log("extension popup received focus event");
            browser.test.assertEq(
              true,
              document.hasFocus(),
              "document should be focused"
            );
            browser.test.notifyPass("focused");
          },
          { once: true }
        );
        browser.test.log(`extension popup loaded`);
      }'''),
}


class PopupFocusTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {DUMMY_PATH: (200, {'Content-Type': 'text/html;charset=utf-8'},
                           b'<html><head><title>Dummy test page</title></head>'
                           b'<body><p>Dummy test page</p></body></html>')}

    def test_01_page_action_focus(self):
        extension = self.load_extension(
            manifest={
                'page_action': {
                    'default_popup': 'popup.html',
                    'show_matches': ['<all_urls>'],
                },
            },
            files=POPUP_FILES)

        extension.startup()

        tab = self.open_tab(DUMMY_PAGE)
        head.click_page_action(self, extension)
        extension.await_finish('focused')
        head_browserAction.close_browser_action(self, extension)
        self.browser.close_target(tab)

        extension.unload()

    def test_02_browser_action_focus(self):
        extension = self.load_extension(
            manifest={
                'browser_action': {'default_popup': 'popup.html'},
            },
            files=POPUP_FILES)
        extension.startup()

        self.browser.click_view(head.action_button(self))
        extension.await_finish('focused')
        head_browserAction.close_browser_action(self, extension)

        extension.unload()
