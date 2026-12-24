"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_duplicate.js.

The add-ons' code is Firefox's, as it is.

gBrowser.pinTab() is a helper add-on's tabs.update() with pinned.
file_slowed_document.sjs is head_mochitest.py's: a page that loads slowly.

Left out: testDuplicateTabLazily, whose second tab is gBrowser.duplicateTab()
with skipLoad, Gecko's own way to a tab that hasn't loaded."""

from extension_test_utils import JS
from firefox import head
from firefox.head_mochitest import slowed_document
from firefox.head_tabs import ROUTES, TabsTest

SLOWED = f'{head.DIR}file_slowed_document.sjs'


class TabsDuplicateTest(TabsTest):
    routes = {
        **ROUTES,
        SLOWED: slowed_document('<iframe src="file_slowed_document_frame.sjs"></iframe>'),
        f'{head.DIR}file_slowed_document_frame.sjs': slowed_document(),
    }

    def pin_selected_tab(self):
        """gBrowser.pinTab() of the selected tab."""
        self.run_background(message='pinned', background=JS('''async () => {
            const [tab] = await browser.tabs.query({active: true, lastFocusedWindow: true});
            await browser.tabs.update(tab.id, {pinned: true});
            browser.test.sendMessage("pinned");
        }'''))

    def test_01_testDuplicateTab(self):
        self.open_foreground_tab('http://example.net/')
        self.run_background(permissions=['tabs'], finish='tabs.duplicate', background=JS('''async function () {
      let [source] = await browser.tabs.query({
        lastFocusedWindow: true,
        active: true,
      });

      let tab = await browser.tabs.duplicate(source.id);

      browser.test.assertEq(
        "http://example.net/",
        tab.url,
        "duplicated tab should have the same URL as the source tab"
      );
      browser.test.assertEq(
        source.index + 1,
        tab.index,
        "duplicated tab should open next to the source tab"
      );
      browser.test.assertTrue(
        tab.active,
        "duplicated tab should be active by default"
      );

      await browser.tabs.remove([source.id, tab.id]);
      browser.test.notifyPass("tabs.duplicate");
    }'''))

    def test_02_testDuplicatePinnedTab(self):
        self.open_foreground_tab('http://example.net/')
        self.pin_selected_tab()
        self.run_background(permissions=['tabs'], finish='tabs.duplicate.pinned',
                            background=JS('''async function () {
      let [source] = await browser.tabs.query({
        lastFocusedWindow: true,
        active: true,
      });
      let tab = await browser.tabs.duplicate(source.id);

      browser.test.assertEq(
        source.index + 1,
        tab.index,
        "duplicated tab should open next to the source tab"
      );
      browser.test.assertFalse(
        tab.pinned,
        "duplicated tab should not be pinned by default, even if source tab is"
      );

      await browser.tabs.remove([source.id, tab.id]);
      browser.test.notifyPass("tabs.duplicate.pinned");
    }'''))

    def test_03_testDuplicateTabInBackground(self):
        self.open_foreground_tab('http://example.net/')
        self.run_background(permissions=['tabs'], finish='tabs.duplicate.background',
                            background=JS('''async function () {
      let tabs = await browser.tabs.query({
        lastFocusedWindow: true,
        active: true,
      });
      let tab = await browser.tabs.duplicate(tabs[0].id, { active: false });
      // Should not be the active tab
      browser.test.assertFalse(tab.active);

      await browser.tabs.remove([tabs[0].id, tab.id]);
      browser.test.notifyPass("tabs.duplicate.background");
    }'''))

    def test_04_testDuplicateTabAtIndex(self):
        self.open_foreground_tab('http://example.net/')
        self.run_background(permissions=['tabs'], finish='tabs.duplicate.index',
                            background=JS('''async function () {
      let tabs = await browser.tabs.query({
        lastFocusedWindow: true,
        active: true,
      });
      let tab = await browser.tabs.duplicate(tabs[0].id, { index: 0 });
      browser.test.assertEq(0, tab.index);

      await browser.tabs.remove([tabs[0].id, tab.id]);
      browser.test.notifyPass("tabs.duplicate.index");
    }'''))

    def test_05_testDuplicatePinnedTabAtIncorrectIndex(self):
        self.open_foreground_tab('http://example.net/')
        self.pin_selected_tab()
        self.run_background(permissions=['tabs'], finish='tabs.duplicate.incorrect_index',
                            background=JS('''async function () {
      let tabs = await browser.tabs.query({
        lastFocusedWindow: true,
        active: true,
      });
      let tab = await browser.tabs.duplicate(tabs[0].id, { index: 0 });
      browser.test.assertEq(1, tab.index);
      browser.test.assertFalse(
        tab.pinned,
        "Duplicated tab should not be pinned"
      );

      await browser.tabs.remove([tabs[0].id, tab.id]);
      browser.test.notifyPass("tabs.duplicate.incorrect_index");
    }'''))

    def test_06_testDuplicateResolvePromiseRightAway(self):
        self.open_foreground_tab(f'http://mochi.test:8888{SLOWED}')
        # The host permission matches the above URL. No :8888 due to bug 1468162.
        self.run_background(permissions=['tabs', 'http://mochi.test/'],
                            finish='tabs.duplicate.resolvePromiseRightAway',
                            background=JS('''async function () {
      let [source] = await browser.tabs.query({
        lastFocusedWindow: true,
        active: true,
      });

      let resolvedRightAway = true;
      browser.tabs.onUpdated.addListener(
        () => {
          resolvedRightAway = false;
        },
        { urls: [source.url] }
      );

      let tab = await browser.tabs.duplicate(source.id);
      // if the promise is resolved before any onUpdated event has been fired,
      // then the promise has been resolved before waiting for the tab to load
      browser.test.assertTrue(
        resolvedRightAway,
        "tabs.duplicate() should resolve as soon as possible"
      );

      // Regression test for bug 1559216
      let code = "document.URL";
      let [result] = await browser.tabs.executeScript(tab.id, { code });
      browser.test.assertEq(
        source.url,
        result,
        "APIs such as tabs.executeScript should be queued until tabs.duplicate has restored the tab"
      );

      await browser.tabs.remove([source.id, tab.id]);
      browser.test.notifyPass("tabs.duplicate.resolvePromiseRightAway");
    }'''))
