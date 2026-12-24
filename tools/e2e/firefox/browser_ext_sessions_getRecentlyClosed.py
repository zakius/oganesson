"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sessions_getRecentlyClosed.js.

The add-ons' code is Firefox's, as it is. The windows hold two web pages, or
three, not one page or about: pages (head_sessions.py).

Left out:
- test_sessions_get_recently_closed_empty_history_in_closed_window: Chromium
  doesn't keep a closed tab that never loaded a page.
- test_sessions_get_recently_closed_no_default_cap: Chromium keeps 25 closed
  tabs and windows at most.
"""

from extension_test_utils import JS
from firefox import head, head_sessions

URL = 'https://example.com/'


class SessionsGetRecentlyClosedTest(head.HttpsTest):

    def open_and_close_tab(self):
        self.browser.close_target(self.open_tab(URL))

    def test_01_sessions_get_recently_closed(self):
        windows = head_sessions.Windows(self)
        extension = self.load_extension(
            manifest={
                'permissions': ['sessions', 'tabs'],
            },
            background=JS('''function background() {
    Promise.all([
      browser.sessions.getRecentlyClosed(),
      browser.tabs.query({ active: true, currentWindow: true }),
    ]).then(([recentlyClosed, tabs]) => {
      browser.test.sendMessage("initialData", {
        recentlyClosed,
        currentWindowId: tabs[0].windowId,
      });
    });

    browser.test.onMessage.addListener((msg, filter) => {
      if (msg == "check-sessions") {
        browser.sessions.getRecentlyClosed(filter).then(recentlyClosed => {
          browser.test.sendMessage("recentlyClosed", recentlyClosed);
        });
      }
    });
  }'''))

        def check_sessions(*args):
            extension.send_message('check-sessions', *args)
            return extension.await_message('recentlyClosed')

        # Open and close a window that will be ignored, to prove that we are removing previous entries
        windows.open_and_close([URL, URL])

        extension.startup()

        initial_data = extension.await_message('initialData')
        initial = initial_data['recentlyClosed']
        current_window_id = initial_data['currentWindowId']

        windows.open_and_close([URL, URL])
        recently_closed = check_sessions()
        head_sessions.check_recently_closed(
            self, head_sessions.only_new_items(recently_closed, initial), 1, current_window_id)

        windows.open_and_close([URL, URL + '?robots', URL + '?mozilla'])
        recently_closed = check_sessions()
        # Check for multiple tabs in most recently closed window
        self.is_(len(recently_closed[0]['window']['tabs']), 3,
                 'most recently closed window has the expected number of tabs')

        self.open_and_close_tab()
        self.open_and_close_tab()

        windows.open_and_close([URL, URL])
        final_result = head_sessions.only_new_items(check_sessions(), initial)
        head_sessions.check_recently_closed(self, final_result, 5, current_window_id)

        self.is_(['window' if 'window' in item else 'tab' for item in final_result],
                 ['window', 'tab', 'tab', 'window', 'window'],
                 'the items are windows and tabs, the newest first')
        self.check(not any('window' in item and 'tab' in item for item in final_result),
                   'no item is both')

        # test with filter
        recently_closed = check_sessions({'maxResults': 2})
        head_sessions.check_recently_closed(
            self, head_sessions.only_new_items(recently_closed, initial), 2, current_window_id)

        extension.unload()
        windows.extension.unload()

    def test_02_sessions_get_recently_closed_navigated(self):
        windows = head_sessions.Windows(self)
        extension = self.load_extension(
            manifest={
                'permissions': ['sessions', 'tabs'],
            },
            background=JS('''function background() {
    browser.sessions
      .getRecentlyClosed({ maxResults: 1 })
      .then(recentlyClosed => {
        let tab = recentlyClosed[0].window.tabs[0];
        browser.test.assertEq(
          "https://example.com/",
          tab.url,
          "Tab in closed window has the expected url."
        );
        browser.test.assertTrue(
          tab.title.includes("mochitest index"),
          "Tab in closed window has the expected title."
        );
        browser.test.notifyPass("getRecentlyClosed with navigation");
      });
  }'''))

        # Test with a window with navigation history.
        window_id = windows.open([URL + '?first', URL + '?other'])
        page = self.browser.page(URL + '?first')
        for url in (URL + '?second', URL):
            self.load_url(page, url)
        page.close()

        windows.close(window_id)

        extension.startup()
        extension.await_finish()
        extension.unload()
        windows.extension.unload()
