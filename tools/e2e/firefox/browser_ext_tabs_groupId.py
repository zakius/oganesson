"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_groupId.js.

The add-on that reads a tab's groupId is Firefox's, as it is.
gBrowser.addTabGroup() is a helper add-on's tabs.group(), which gives the
group's number too, so the port checks the number that every add-on gets.

Left out: the group IDs of Firefox's tabbrowser and the map from them to the
API's numbers, both Gecko's own."""

from extension_test_utils import JS
from firefox.head_tabs import TabsTest


class TabsGroupIdTest(TabsTest):

    def get_current_tab_group_id(self):
        """getCurrentTabGroupId()"""
        extension = self.load_extension(background=JS('''async function background() {
      const [tab] = await browser.tabs.query({
        active: true,
        lastFocusedWindow: true,
      });
      browser.test.assertTrue(
        Number.isSafeInteger(tab.groupId),
        `groupId is safe integer: ${tab.groupId}`
      );
      browser.test.assertTrue(
        tab.groupId >= 0,
        `groupId is non-negative integer: ${tab.groupId}`
      );
      const tabRepeated = await browser.tabs.get(tab.id);
      browser.test.assertEq(
        tab.groupId,
        tabRepeated.groupId,
        "groupId should consistently return the same value"
      );
      const tabs = await browser.tabs.query({ groupId: tab.groupId });
      browser.test.assertEq(
        tabs.length,
        1,
        "tabs.query({ groupId }) found the one and only tab in that group"
      );
      browser.test.assertEq(tab.id, tabs[0].id, "Got expected tab");
      browser.test.sendMessage("ext_groupId", tab.groupId);
    }'''))
        extension.startup()
        group_id = extension.await_message('ext_groupId')
        extension.unload()
        return group_id

    def test_01_tabs_Tab_groupId(self):
        tab1 = self.open_foreground_tab('https://example.com/?1')
        tab2 = self.open_foreground_tab('https://example.com/?2')

        helper = self.load_extension(
            manifest={'permissions': ['tabs']},
            background=JS('''() => {
                browser.test.onMessage.addListener(async url => {
                    const [tab] = await browser.tabs.query({url});
                    const groupId = await browser.tabs.group({tabIds: tab.id});
                    browser.test.sendMessage("grouped", groupId);
                });
            }'''))
        helper.startup()

        def add_tab_group(page):
            helper.send_message(page.url)
            return helper.await_message('grouped')

        group1 = add_tab_group(tab1)
        group2 = add_tab_group(tab2)

        self.select_tab(tab1)
        id1 = self.get_current_tab_group_id()
        self.is_(self.get_current_tab_group_id(), id1, 'Same groupId across extensions')
        self.is_(id1, group1, "The first tab's group")

        self.select_tab(tab2)
        id2 = self.get_current_tab_group_id()
        self.is_(self.get_current_tab_group_id(), id2, 'Same groupId across extensions')
        self.is_(id2, group2, "The second tab's group")

        self.assertNotEqual(id1, id2, 'Independent tab groups have different ID')

        # Move tab to another tab group.
        group3 = add_tab_group(tab2)
        id3 = self.get_current_tab_group_id()
        self.assertNotEqual(id2, id3, 'New tab group has different tab group ID')
        self.is_(id3, group3, "The second tab's new group")

        helper.unload()
