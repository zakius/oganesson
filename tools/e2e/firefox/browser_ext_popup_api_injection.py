"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_popup_api_injection.js.

The add-on's code is Firefox's, as it is, and so are the two pages of
example.com, from a local server here. The clicks are real ones, on the
add-on's buttons in the toolbar and the location bar. Firefox reads the
pages' errors from its console service; here they are CONSOLE lines of the
browser's log.
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_browserAction, head_pageAction
from harness import Page, wait_for

DIR = '/browser/browser/components/extensions/test/browser'
BASE = f'http://example.com{DIR}'


def injection_page(name):
    """file_popup_api_injection_a.html and file_popup_api_injection_b.html"""
    return 200, {'Content-Type': 'text/html'}, f'''<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <script type="application/javascript">
    "use strict";
    throw new Error(`WebExt Privilege Escalation: {name}: typeof(browser) = ${{typeof(browser)}}`);
  </script>
</head>
</html>
'''.encode()


class PopupApiInjectionTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        f'{DIR}/file_popup_api_injection_a.html': injection_page('BrowserAction'),
        f'{DIR}/file_popup_api_injection_b.html': injection_page('PageAction'),
    }

    def console_message(self, text):
        """promiseConsoleMessage()"""
        def found():
            with open(self.browser.log_path, errors='replace') as log:
                return next((line for line in log if text in line), None)
        return wait_for(found, what=f'the console message {text!r}')

    def close_web_popup(self, url):
        """The popup closes, whose page is a website's."""
        page = next(t for t in self.browser.targets() if t['url'] == url)
        self.browser.close_target(Page(page))
        wait_for(lambda: head_pageAction.popup_view(self) is None, what='the popup to close')

    def test_01_page_action_popup(self):
        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_popup': f'{BASE}/file_popup_api_injection_a.html',
                    'default_area': 'navbar',
                },
                'page_action': {
                    'default_popup': f'{BASE}/file_popup_api_injection_b.html',
                },
            },

            files={
                'popup-a.html': '''<html><head><meta charset="utf-8">
                       <script type="application/javascript" src="popup-a.js"></script></head></html>''',
                'popup-a.js': 'browser.test.sendMessage("from-popup-a");',

                'popup-b.html': '''<html><head><meta charset="utf-8">
                       <script type="application/javascript" src="popup-b.js"></script></head></html>''',
                'popup-b.js': 'browser.test.sendMessage("from-popup-b");',
            },

            background=JS('''function () {
      let tabId;
      browser.tabs.query({ active: true, currentWindow: true }, tabs => {
        tabId = tabs[0].id;
        browser.pageAction.show(tabId).then(() => {
          browser.test.sendMessage("ready");
        });
      });

      browser.test.onMessage.addListener(() => {
        browser.browserAction.setPopup({ popup: "/popup-a.html" });
        browser.pageAction.setPopup({ tabId, popup: "popup-b.html" });

        browser.test.sendMessage("ok");
      });
    }'''))

        extension.startup()
        extension.await_message('ready')

        # Check that unprivileged documents don't get the API.
        # BrowserAction:
        self.browser.click_view(head.action_button(self))
        head_pageAction.wait_popup_shown(self)

        message = self.console_message('WebExt Privilege Escalation: BrowserAction')
        self.check('WebExt Privilege Escalation: BrowserAction: typeof(browser) = undefined'
                   in message, f'No BrowserAction API injection: {message}')

        self.close_web_popup(f'{BASE}/file_popup_api_injection_a.html')

        # PageAction
        head.click_page_action(self, extension)

        message = self.console_message('WebExt Privilege Escalation: PageAction')
        self.check('WebExt Privilege Escalation: PageAction: typeof(browser) = undefined'
                   in message, f'No PageAction API injection: {message}')

        self.close_web_popup(f'{BASE}/file_popup_api_injection_b.html')

        # Check that privileged documents *do* get the API.
        extension.send_message('next')
        extension.await_message('ok')

        head_browserAction.open_browser_action_panel(self, extension, pinned=True)
        extension.await_message('from-popup-a')
        head_browserAction.close_browser_action(self, extension)

        head.click_page_action(self, extension)
        extension.await_message('from-popup-b')
        head_browserAction.close_browser_action(self, extension)

        extension.unload()
