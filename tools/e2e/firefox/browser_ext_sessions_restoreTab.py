"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sessions_restoreTab.js.

The add-ons' code is Firefox's, as it is. The user reopens the closed tab with
Ctrl+Shift+T, for SessionStore.undoCloseTab(). The tabs of the second test are
web pages, since Chromium doesn't keep a closed blank tab.
"""

from extension_test_utils import JS
from firefox import head, head_sessions
from harness import wait_for

URL = 'https://example.com/'


class SessionsRestoreTabTest(head.HttpsTest):

    def test_01_restoring_modified_tab(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs', '<all_urls>'],
            },
            background=JS('''function background() {
    browser.tabs.create({ url: "https://example.com/" });
    browser.test.onMessage.addListener(msg => {
      if (msg == "change-tab") {
        browser.tabs.executeScript({ code: 'location.href += "?changedTab";' });
      }
    });
  }'''))

        content_script_tab_url = 'https://example.com/?changedTab'

        def tab_at(url):
            return wait_for(lambda: next(
                (head.Page(target) for target in self.browser.targets()
                 if target['type'] == 'page' and target['url'] == url), None), what=f'a tab at {url}')

        extension.startup()
        first_tab = tab_at(URL)
        first_tab.wait_loaded('the first tab')
        extension.send_message('change-tab')

        def changed():
            try:
                return first_tab.eval('[location.href, document.readyState]') == [
                    content_script_tab_url, 'complete']
            except RuntimeError:  # the context of the page that goes away
                return False
        wait_for(changed, what='the changed address')
        self.browser.close_target(first_tab)

        self.browser.key('ctrl+shift+t')
        restored_tab = tab_at(content_script_tab_url)
        restored_tab.wait_loaded('the restored tab')
        self.is_(restored_tab.eval('location.href'), content_script_tab_url, 'Got expected URL')

        extension.unload()
        self.browser.close_target(restored_tab)

    def test_02_restoring_closed_tab_with_too_large_index(self):
        windows = head_sessions.Windows(self)
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs', 'sessions'],
            },
            background=JS('''function background() {
    browser.test.onMessage.addListener(async msg => {
      if (msg != "restoreTab") {
        return;
      }
      const recentlyClosed = await browser.sessions.getRecentlyClosed({
        maxResults: 2,
      });
      let tabWithTooLargeIndex;
      for (const info of recentlyClosed) {
        if (info.tab && info.tab.index > 1) {
          tabWithTooLargeIndex = info.tab;
          break;
        }
      }
      const onRestored = tab => {
        browser.tabs.onCreated.removeListener(onRestored);
        browser.test.sendMessage("restoredTab", tab);
      };
      browser.tabs.onCreated.addListener(onRestored);
      browser.sessions.restore(tabWithTooLargeIndex.sessionId);
    });
  }'''))

        window_id = windows.open([URL, URL + '?0', URL + '?1'])
        # Close the rightmost tab at first
        self.browser.close_target(self.browser.page(URL + '?1'))
        self.browser.close_target(self.browser.page(URL + '?0'))

        extension.startup()
        extension.send_message('restoreTab')
        restored_tab = extension.await_message('restoredTab')
        self.is_(restored_tab['index'], 1, 'Got valid index')

        extension.unload()
        windows.close(window_id)
        windows.extension.unload()
