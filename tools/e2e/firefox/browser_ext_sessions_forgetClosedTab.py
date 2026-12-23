"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sessions_forgetClosedTab.js.

The add-ons' code is Firefox's, as it is. Two differences:
- The group's tabs close one by one, since nothing here closes a group at
  once, as TabGroupTestUtils.removeTabGroup() does.
- test_sessions_forget_closed_tab_private isn't ported: Chromium keeps no
  closed tabs of private windows, so there is none to forget."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = '''function background() {
    browser.test.onMessage.addListener((msg, windowId, sessionId) => {
      if (msg === "check-sessions") {
        browser.sessions.getRecentlyClosed().then(recentlyClosed => {
          browser.test.sendMessage("recentlyClosed", recentlyClosed);
        });
      } else if (msg === "forget-tab") {
        browser.sessions.forgetClosedTab(windowId, sessionId).then(
          () => {
            browser.test.sendMessage("forgot-tab");
          },
          error => {
            browser.test.sendMessage("forget-reject", error.message);
          }
        );
      }
    });
  }'''


class SessionsForgetClosedTabTest(FirefoxTest):

    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'},
                    b'<!DOCTYPE html><title>example.com</title>')}

    def get_extension(self):
        return self.load_extension(manifest={'permissions': ['sessions', 'tabs']},
                                   background=JS(BACKGROUND))

    def open_and_close_tab(self, url):
        self.browser.close_target(self.open_tab(url))

    def recently_closed(self, extension):
        extension.send_message('check-sessions')
        return extension.await_message('recentlyClosed')

    def test_01_sessions_forget_closed_tab(self):
        extension = self.get_extension()
        extension.startup()

        tab_url = 'http://example.com/'
        self.open_and_close_tab(tab_url)
        self.open_and_close_tab(tab_url)

        recently_closed = self.recently_closed(extension)
        recently_closed_tab = recently_closed[0]['tab']

        # Check that forgetting a tab works properly
        extension.send_message('forget-tab', recently_closed_tab['windowId'],
                               recently_closed_tab['sessionId'])
        extension.await_message('forgot-tab')
        remaining = self.recently_closed(extension)
        self.is_(len(remaining), len(recently_closed) - 1, 'One tab was forgotten.')
        self.is_(remaining[0]['tab']['sessionId'], recently_closed[1]['tab']['sessionId'],
                 'The correct tab was forgotten.')

        # Check that re-forgetting the same tab fails properly
        extension.send_message('forget-tab', recently_closed_tab['windowId'],
                               recently_closed_tab['sessionId'])
        self.is_(extension.await_message('forget-reject'),
                 f"Could not find closed tab using sessionId {recently_closed_tab['sessionId']}.",
                 'The error of a forgotten tab')

        remaining = self.recently_closed(extension)
        self.is_(len(remaining), len(recently_closed) - 1, 'No extra tab was forgotten.')
        self.is_(remaining[0]['tab']['sessionId'], recently_closed[1]['tab']['sessionId'],
                 'The correct tab remains.')

        extension.unload()

    def test_02_sessions_forget_closed_tab_in_closed_group(self):
        extension = self.get_extension()
        extension.startup()

        self.open_and_close_tab('http://example.com/?single')

        pages = [self.open_tab(f'http://example.com/?group{i}') for i in (1, 2)]
        worker = self.browser.extension_background(extension.id)
        try:
            worker.eval("""browser.tabs.query({url: 'http://example.com/*'}).then(tabs =>
                browser.tabs.group({tabIds: tabs.filter(t => t.url.includes('?group'))
                                                .map(t => t.id)}))""")
        finally:
            worker.close()
        for page in pages:
            self.browser.close_target(page)

        def closed_tabs():
            return [session['tab'] for session in self.recently_closed(extension)
                    if 'tab' in session]

        closed = closed_tabs()
        group_tab = next(tab for tab in closed if tab['url'] == 'http://example.com/?group1')
        extension.send_message('forget-tab', group_tab['windowId'], group_tab['sessionId'])
        extension.await_message('forgot-tab')

        self.is_([tab['sessionId'] for tab in closed_tabs()],
                 [tab['sessionId'] for tab in closed if tab is not group_tab],
                 "Only the group's first tab was forgotten.")

        extension.unload()
