"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_remove.js.

The add-ons' code is Firefox's, as it is. SessionWindowUI.undoCloseTab() is
Ctrl+Shift+T here, the browser's own. Firefox's reopens every tab that one
tabs.remove() closed in the window, and Chromium's the last tab closed in any
window, so the test presses it once for each tab. The test's own reads of
gBrowser are the add-on's tabs.query()."""

import json
import subprocess

from extension_test_utils import JS
from firefox import head, head_tab_pages
from harness import wait_for

PAGE = head_tab_pages.ROUTES['/']


class TabsRemoveTest(head.HttpsTest):
    https_routes = {path: PAGE for path in (
        '/', '/1', '/closeme/2', '/closeme/3', '/4', '/closeme/5', '/closeme/6')}

    def tabs(self, extension):
        page = self.browser.extension_background(extension.id)
        try:
            return json.loads(page.eval(
                'browser.tabs.query({}).then(tabs => JSON.stringify(tabs))', gesture=False))
        finally:
            page.close()

    def tab_urls(self, extension):
        """The URLs of each window's tabs, the first window first."""
        windows = {}
        for tab in sorted(self.tabs(extension), key=lambda tab: tab['index']):
            windows.setdefault(tab['windowId'], []).append(tab['url'])
        return [windows[window] for window in sorted(windows)]

    def undo_close_tab(self, extension):
        count = sum(len(urls) for urls in self.tab_urls(extension))
        # key() may take the window that the other one covers, whose page
        # drops the key.
        window = subprocess.run(['xdotool', 'search', '--onlyvisible', '--name', ' - oganesson$'],
                                env=self.browser.env(), capture_output=True, text=True,
                                check=True).stdout.split()[0]
        self.browser.xdotool('windowraise', window)
        self.browser.key('ctrl+shift+t')
        wait_for(lambda: sum(len(urls) for urls in self.tab_urls(extension)) == count + 1,
                 what='the closed tab to come back')
        # The next key press goes to this tab, which drops it until it has loaded.
        wait_for(lambda: all(tab['status'] == 'complete' for tab in self.tabs(extension)),
                 what='the tab that came back to load')

    def test_01_undoCloseAfterExtRemovesOneTab(self):
        head_tab_pages.blank_first_tab(self)
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
            },
            background=JS('''async function () {
      let tabs = await browser.tabs.query({});

      browser.test.assertEq(3, tabs.length, "Should have 3 tabs");

      let tabIdsToRemove = (
        await browser.tabs.query({
          url: "https://example.com/closeme/*",
        })
      ).map(tab => tab.id);

      await browser.tabs.remove(tabIdsToRemove);
      browser.test.sendMessage("removedtabs");
    }'''))

        tab1 = self.open_tab('https://example.com/1')
        self.open_tab('https://example.com/closeme/2')

        extension.startup()
        extension.await_message('removedtabs')

        first = ['about:blank', 'https://example.com/1']
        wait_for(lambda: self.tab_urls(extension) == [first],
                 what='2 tabs, once extension has closed a tab')

        self.undo_close_tab(extension)

        wait_for(lambda: self.tab_urls(extension) == [[*first, 'https://example.com/closeme/2']],
                 what='the restored tab at index 2 to have the expected URL')

        extension.unload()
        self.browser.close_target(self.browser.page('https://example.com/closeme/2'))
        self.browser.close_target(tab1)

    def test_02_undoCloseAfterExtRemovesMultipleTabs(self):
        head_tab_pages.blank_first_tab(self)
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
            },
            background=JS('''async function () {
      let tabIds = (await browser.tabs.query({})).map(tab => tab.id);

      browser.test.assertEq(
        8,
        tabIds.length,
        "Should have 8 total tabs (4 in each window: the initial blank tab and the 3 opened by this test)"
      );

      let tabIdsToRemove = (
        await browser.tabs.query({
          url: "https://example.com/closeme/*",
        })
      ).map(tab => tab.id);

      await browser.tabs.remove(tabIdsToRemove);

      browser.test.sendMessage("removedtabs");
    }'''))

        for path in ('1', 'closeme/2', 'closeme/3'):
            self.open_tab(f'https://example.com/{path}')

        window2 = head.open_new_browser_window(self)

        for path in ('4', 'closeme/5', 'closeme/6'):
            self.open_tab(f'https://example.com/{path}')

        extension.startup()
        extension.await_message('removedtabs')

        first = ['about:blank', 'https://example.com/1']
        second = ['about:blank', 'https://example.com/4']
        wait_for(lambda: self.tab_urls(extension) == [first, second],
                 what='2 tabs still open in each window, after closing tabs')

        for _ in range(4):
            self.undo_close_tab(extension)

        restored = [
            [*first, 'https://example.com/closeme/2', 'https://example.com/closeme/3'],
            [*second, 'https://example.com/closeme/5', 'https://example.com/closeme/6'],
        ]
        wait_for(lambda: self.tab_urls(extension) == restored,
                 what='the restored tabs of each window to have the expected URLs')

        extension.unload()
        head.close_window(self, window2)
        for path in ('1', 'closeme/2', 'closeme/3'):
            self.browser.close_target(self.browser.page(f'https://example.com/{path}'))

    def test_03_closeWindowIfExtClosesAllTabs(self):
        extension = self.load_extension(
            background=JS('''async function () {
      let tabsToRemove = await browser.tabs.query({ currentWindow: true });

      let currentWindowId = tabsToRemove[0].windowId;

      browser.test.assertEq(
        2,
        tabsToRemove.length,
        "Current window should have 2 tabs to remove"
      );

      await browser.tabs.remove(tabsToRemove.map(tab => tab.id));

      await browser.test.assertRejects(
        browser.windows.get(currentWindowId),
        RegExp(`Invalid window ID: ${currentWindowId}`),
        "After closing tabs, 2nd window should be closed and querying for it should be rejected"
      );

      browser.test.notifyPass("done");
    }'''))

        head.open_new_browser_window(self)

        self.open_tab('https://example.com/')

        extension.startup()
        extension.await_finish('done')
        extension.unload()
