"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_tabs_splitViewId.html.

The add-on's code is Firefox's, but for the split view that doesn't exist: its
ID is 1e9, as Number.MAX_SAFE_INTEGER is more than Chromium's integers hold."""

from extension_test_utils import JS
from firefox.head_tabs import TabsTest


class DefaultSplitViewIdTest(TabsTest):

    def test_01_default_splitViewId_value(self):
        self.run_background(message='done', background=JS('''async function background() {
      const tab = await browser.tabs.create({});
      browser.test.assertEq(
        -1,
        browser.tabs.SPLIT_VIEW_ID_NONE,
        "Expected value of SPLIT_VIEW_ID_NONE constant"
      );
      browser.test.assertEq(
        -1,
        tab.splitViewId,
        "tab.splitViewId defaults to -1 (SPLIT_VIEW_ID_NONE)"
      );
      let tabs = await browser.tabs.query({ splitViewId: -1 });
      browser.test.assertTrue(
        tabs.some(t => t.id === tab.id),
        "Found tab without split view, with tabs.query({ splitViewId: -1})"
      );
      browser.test.assertDeepEq(
        [],
        await browser.tabs.query({ splitViewId: 1e9 }),
        "tabs.query() for non-existing splitViewId should return empty list"
      );
      await browser.tabs.remove(tab.id);
      browser.test.sendMessage("done");
    }'''))
