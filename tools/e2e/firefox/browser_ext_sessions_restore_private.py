"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sessions_restore_private.js.

The add-on's code is Firefox's, as it is.

Left out, since Chromium keeps no closed tabs of private windows:
- the "spanning" add-on's restore() of the closed private tab.
- restore() without a session ID, which Firefox refuses while the last closed
  tab is a private one. Here the last closed tab is the other window's.
- the pref browser.sessionstore.closedTabsFromAllWindows, Firefox's own.
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_sessions
from harness import wait_for


class SessionsRestorePrivateTest(FirefoxTest):

    hosts = ('example.com', 'example.org')
    routes = {'/': (200, {'Content-Type': 'text/html'},
                    b'<!DOCTYPE html><title>page</title>')}

    def run_test_extension(self, incognito_override):
        windows = head_sessions.Windows(self)
        extension = self.load_extension(
            manifest={
                'permissions': ['sessions', 'tabs'],
            },
            background=JS('''function background() {
    browser.test.onMessage.addListener(async (msg, sessionId) => {
      let result;
      try {
        result = await browser.sessions.restore(sessionId);
      } catch (e) {
        result = { error: e.message };
      }
      browser.test.sendMessage("result", result);
    });
  }'''),
            incognito_override=incognito_override)
        extension.startup()

        # open and close a tab in the non-private window
        url = 'http://example.org/?notprivate'
        self.browser.close_target(self.open_tab(url))
        closed_tab = windows.recently_closed()[0]['tab']
        self.is_(closed_tab['url'], url, 'The closed tab is the first one')

        # open & close a tab in the private window
        private_page = head.open_private_window(self)
        private_window_id = head.window_of(self, private_page)
        self.browser.key('ctrl+t')
        self.load_url(private_page, 'http://example.org/?private')
        self.browser.close_target(private_page)

        # Try to restore the last-closed tab in the non-private window
        extension.send_message('restore', closed_tab['sessionId'])
        tab = extension.await_message('result').get('tab')
        self.check(tab, 'restore returned a tab')
        self.is_({'incognito': tab['incognito'], 'index': tab['index']},
                 {'incognito': False, 'index': closed_tab['index']},
                 "Restoring the non-private tab didn't match expected result")
        wait_for(lambda: windows.eval(f'return (await browser.tabs.get({tab["id"]})).url;') == url,
                 what='the restored tab to load')

        # Close the private window and cleanup
        head.close_window(self, private_window_id)
        windows.eval(f'await browser.tabs.remove({tab["id"]});')
        extension.unload()
        windows.extension.unload()

    def test_01_sessions_get_recently_closed_private_incognito_spanning(self):
        self.run_test_extension('spanning')

    def test_02_sessions_get_recently_closed_private_incognito_not_allowed(self):
        self.run_test_extension('not_allowed')
