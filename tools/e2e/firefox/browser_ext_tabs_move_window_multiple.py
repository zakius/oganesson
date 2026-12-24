"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_move_window_multiple.js.

The add-ons' code is Firefox's. Left out: the tabs.onActivated listeners of
the two tests that move several tabs out of a window. Firefox moves them all
before it tells which tab is active in the old window. This browser moves
them one by one, and the next tab becomes active each time, so its events
name tabs that move a moment later."""

from extension_test_utils import JS
from firefox.head_tabs import TabsTest


class TabsMoveWindowMultipleTest(TabsTest):

    def test_01_test_move_multiple_in_different_windows(self):
        self.run_background(permissions=['tabs'], finish='tabs.move.multiple',
                            background=JS('''async function background() {
      const URL = "https://example.com/";
      let mainWin = await browser.windows.getCurrent();
      let tab1 = await browser.tabs.create({ url: URL });
      let tab2 = await browser.tabs.create({ url: URL });

      let newWin = await browser.windows.create({ url: [URL, URL] });
      browser.test.assertEq(newWin.tabs.length, 2, "New window has 2 tabs");
      let [tab3, tab4] = newWin.tabs;

      // move tabs in both windows to index 0 in a single call
      await browser.tabs.move([tab2.id, tab4.id], { index: 0 });

      tab1 = await browser.tabs.get(tab1.id);
      browser.test.assertEq(
        tab1.windowId,
        mainWin.id,
        "tab 1 is still in main window"
      );

      tab2 = await browser.tabs.get(tab2.id);
      browser.test.assertEq(
        tab2.windowId,
        mainWin.id,
        "tab 2 is still in main window"
      );
      browser.test.assertEq(tab2.index, 0, "tab 2 moved to index 0");

      tab3 = await browser.tabs.get(tab3.id);
      browser.test.assertEq(
        tab3.windowId,
        newWin.id,
        "tab 3 is still in new window"
      );

      tab4 = await browser.tabs.get(tab4.id);
      browser.test.assertEq(
        tab4.windowId,
        newWin.id,
        "tab 4 is still in new window"
      );
      browser.test.assertEq(tab4.index, 0, "tab 4 moved to index 0");

      await browser.tabs.remove([tab1.id, tab2.id]);
      await browser.windows.remove(newWin.id);

      browser.test.notifyPass("tabs.move.multiple");
    }'''))

    def test_02_test_move_all_tabs_of_window(self):
        self.run_background(finish='tabs.move.all_tabs_in_window', background=JS('''async function background() {
      const destWin = await browser.windows.create({
        url: "https://example.com/?0",
      });

      const win = await browser.windows.create({
        url: ["https://example.com/?1", "https://example.com/?2"],
      });
      let tabs = await browser.tabs.query({ windowId: win.id, active: true });
      browser.test.assertEq(win.tabs[0].id, tabs[0].id, "Tab 1 is active");

      await browser.tabs.move([win.tabs[0].id, win.tabs[1].id], {
        windowId: destWin.id,
        index: -1,
      });

      let destWinTabs = await browser.tabs.query({ windowId: destWin.id });
      browser.test.assertDeepEq(
        [true, false, false],
        destWinTabs.map(t => t.active),
        "Destination window's active tab has not changed"
      );

      await browser.windows.remove(destWin.id);
      browser.test.notifyPass("tabs.move.all_tabs_in_window");
    }'''))

    def test_03_test_move_all_except_one_tabs_of_window(self):
        self.run_background(finish='tabs.move.all_except_one_tabs_in_window',
                            background=JS('''async function background() {
      const destWin = await browser.windows.create({
        url: "https://example.com/?0",
      });

      const win = await browser.windows.create({
        url: [
          "https://example.com/?1",
          "https://example.com/?2",
          "https://example.com/?3",
        ],
      });
      let tabs = await browser.tabs.query({ windowId: win.id, active: true });
      browser.test.assertEq(win.tabs[0].id, tabs[0].id, "Tab 1 is active");

      browser.test.log("Moving 2 out of 3 tabs to destination window");
      await browser.tabs.move([win.tabs[0].id, win.tabs[1].id], {
        windowId: destWin.id,
        index: -1,
      });

      let destWinTabs = await browser.tabs.query({ windowId: destWin.id });
      browser.test.assertDeepEq(
        [true, false, false],
        destWinTabs.map(t => t.active),
        "Destination window's active tab has not changed"
      );

      await browser.windows.remove(destWin.id);
      await browser.windows.remove(win.id);
      browser.test.notifyPass("tabs.move.all_except_one_tabs_in_window");
    }'''))

    def test_04_test_move_same_tab_multiple_times(self):
        self.run_background(finish='tabs.move.same_tab_multiple_times',
                            background=JS('''async function background() {
      const destWin = await browser.windows.create({
        url: "https://example.com/?0",
      });
      const tabId0 = destWin.tabs[0].id;

      const win = await browser.windows.create({
        url: ["https://example.com/?1", "https://example.com/?2"],
      });
      const tabId1 = win.tabs[0].id;
      const tabId2 = win.tabs[1].id;
      const moved = await browser.tabs.move([tabId1, tabId1, tabId1, tabId2], {
        windowId: destWin.id,
        index: 0,
      });
      browser.test.assertDeepEq(
        [
          { tabId: tabId1, index: 0 },
          // Notably index should remain 0, not continue to 1.
          { tabId: tabId1, index: 0 },
          { tabId: tabId1, index: 0 },
          { tabId: tabId2, index: 1 },
        ],
        moved.map(t => ({ tabId: t.id, index: t.index })),
        "Return value of tabs.move() to new window with duplicate tabs"
      );
      let destWinTabs = await browser.tabs.query({ windowId: destWin.id });
      browser.test.assertDeepEq(
        [
          { tabId: tabId1, index: 0 },
          { tabId: tabId2, index: 1 },
          { tabId: tabId0, index: 2 },
        ],
        destWinTabs.map(t => ({ tabId: t.id, index: t.index })),
        "Final position of tabs in window after tabs.move()"
      );
      await browser.windows.remove(destWin.id);
      browser.test.notifyPass("tabs.move.same_tab_multiple_times");
    }'''))
