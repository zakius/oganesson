"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_popup_links_open_in_tabs.js.

The add-on's code is Firefox's, as it is. https://example.com is a local
HTTPS server here. clickBrowserAction() is a real click on the add-on's
toolbar button. As in Firefox, the test clicks the link from a script.
"""

from extension_test_utils import JS
from firefox import head, head_browserAction
from harness import Page, wait_for

LINK = 'https://example.com/popup-page-link'


class PopupLinksOpenInTabsTest(head.HttpsTest):
    https_routes = {'/popup-page-link': (200, {'Content-Type': 'text/html'},
                                         b'<!DOCTYPE html><title>popup page link</title>')}

    def test_01_popup_links_open_tabs(self):
        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_popup': 'popup.html',
                },
            },

            files={
                'popup.html': '''<!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
            <script src="popup.js" type="text/javascript"></script>
          </head>
          <body style="height: 100px;">
            <h1>Extension Popup</h1>
            <a href="https://example.com/popup-page-link">popup page link</a>
          </body>
        </html>''',
                'popup.js': JS('''function () {
        window.onload = () => {
          browser.test.sendMessage("from-popup", "popup-a");
        };
      }'''),
            })

        extension.startup()

        popup = head_browserAction.open_browser_action_panel(self, extension, pinned=True)
        extension.await_message('from-popup')
        popup.eval('document.querySelector("a").click()', gesture=False)
        # Got a new tab created on the expected url
        new_tab = wait_for(lambda: next((t for t in self.browser.targets()
                                         if t['type'] == 'page' and t['url'] == LINK), None),
                           what=f'a new tab at {LINK}')
        self.browser.close_target(Page(new_tab))

        head_browserAction.close_browser_action(self, extension)
        extension.unload()
