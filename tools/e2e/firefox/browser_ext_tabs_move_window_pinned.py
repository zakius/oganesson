"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_move_window_pinned.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS
from firefox.head_tabs import TabsTest


class TabsMoveWindowPinnedTest(TabsTest):

    def test_01_move_window_pinned(self):
        self.run_background(permissions=['tabs'], finish='tabs.move.pin',
                            background=JS('''async function background() {
      const URL = "https://example.com/";

      let mainWin = await browser.windows.getCurrent();
      let tab = await browser.tabs.create({ url: URL });

      let newWin = await browser.windows.create({ url: URL });
      let tab2 = newWin.tabs[0];
      await browser.tabs.update(tab2.id, { pinned: true });

      // Try to move a tab before the pinned tab.  The move should be ignored.
      let moved = await browser.tabs.move(tab.id, {
        windowId: newWin.id,
        index: 0,
      });
      browser.test.assertEq(moved.length, 0, "move() returned no moved tab");

      tab = await browser.tabs.get(tab.id);
      browser.test.assertEq(
        tab.windowId,
        mainWin.id,
        "Tab stayed in its original window"
      );

      await browser.tabs.remove(tab.id);
      await browser.windows.remove(newWin.id);
      browser.test.notifyPass("tabs.move.pin");
    }'''))
