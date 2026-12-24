"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sessions_getRecentlyClosed_private.js.

The add-on's code is Firefox's, as it is. The browser runs one private window
for each add-on, as Firefox's test does.

Left out: the "spanning" add-on, which sees the closed tabs of the private
window in Firefox. Chromium keeps no closed tabs of private windows.
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_sessions


class SessionsGetRecentlyClosedPrivateTest(FirefoxTest):

    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'},
                    b'<!DOCTYPE html><title>example.com</title>')}

    def private_tab(self):
        """openNewForegroundTab() in the private window, which has the focus:
        the user's new tab (Ctrl+T). Not Browser.key(), which may focus the
        test's first window before."""
        before = {target['id'] for target in self.browser.targets()}
        self.browser.xdotool('key', 'ctrl+t')
        page = head.wait_for(lambda: next(
            (head.Page(target) for target in self.browser.targets()
             if target['type'] == 'page' and target['id'] not in before), None),
            what='the new private tab')
        self.load_url(page, 'http://example.com/')
        return page

    def run_test_extension(self, incognito_override=None):
        extension = self.load_extension(
            manifest={
                'permissions': ['sessions', 'tabs'],
            },
            background=JS('''function background() {
    browser.test.onMessage.addListener((msg, filter) => {
      if (msg == "check-sessions") {
        browser.sessions.getRecentlyClosed(filter).then(recentlyClosed => {
          browser.test.sendMessage("recentlyClosed", recentlyClosed);
        });
      }
    });
  }'''),
            incognito_override=incognito_override)

        # Open a private browsing window.
        private_page = head.open_private_window(self)
        private_window_id = head.window_of(self, private_page)

        extension.startup()

        def check_sessions():
            extension.send_message('check-sessions')
            return extension.await_message('recentlyClosed')
        initial = check_sessions()

        # Open and close two tabs in the private window
        for _ in range(2):
            tab = self.private_tab()
            self.is_(head.window_of(self, tab), private_window_id, 'the tab is a private one')
            self.browser.close_target(tab)

        head_sessions.check_recently_closed(
            self, head_sessions.only_new_items(check_sessions(), initial), 0,
            private_window_id, True)

        # Close the private window.
        head.close_window(self, private_window_id)

        self.is_(len(head_sessions.only_new_items(check_sessions(), initial)), 0,
                 'the closed private window info was not found in recently closed data')

        extension.unload()

    def test_01_sessions_get_recently_closed_default(self):
        self.run_test_extension()

    def test_02_sessions_get_recently_closed_private_incognito(self):
        self.run_test_extension('not_allowed')
