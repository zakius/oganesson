"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_tabs_groupId.html.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS
from firefox.head_tabs import TabsTest


class TabsDefaultGroupIdTest(TabsTest):

    def test_01_default_groupId_value(self):
        self.run_background(message='done', background=JS('''async function background() {
      const tab = await browser.tabs.create({});
      browser.test.assertEq(
        -1,
        tab.groupId,
        "tab.groupId defaults to -1 (TAB_GROUP_ID_NONE)"
      );
      let tabs = await browser.tabs.query({ groupId: -1 });
      browser.test.assertTrue(
        tabs.some(t => t.id === tab.id),
        "Found ungrouped tab with tabs.query({ groupId: -1})"
      );
      browser.test.assertDeepEq(
        [],
        await browser.tabs.query({ groupId: 123456789 }),
        "tabs.query() for non-existing groupId should return empty list"
      );
      await browser.tabs.remove(tab.id);
      browser.test.sendMessage("done");
    }'''))
