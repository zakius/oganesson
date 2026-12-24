"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabGroups_private.js.

The add-ons' code is Firefox's, with the full stop at the end of Chromium's
error, and one other order: a tab that goes from its group to a new one ends
the old group before the new one starts."""

from extension_test_utils import JS
from firefox.head_tabs import TabsTest


class TabGroupsPrivateTest(TabsTest):

    def test_01_events_from_private_browsing(self):
        without_access = self.load_extension(
            manifest={'permissions': ['tabGroups']},
            background=JS('''function background() {
      browser.tabGroups.onCreated.addListener(group => {
        browser.test.fail(`Unexpected onCreated: ${JSON.stringify(group)}`);
      });
      browser.tabGroups.onMoved.addListener(group => {
        browser.test.fail(`Unexpected onMoved: ${JSON.stringify(group)}`);
      });
      browser.tabGroups.onRemoved.addListener(group => {
        browser.test.fail(`Unexpected onRemoved: ${JSON.stringify(group)}`);
      });
      browser.tabGroups.onUpdated.addListener(group => {
        browser.test.fail(`Unexpected onUpdated: ${JSON.stringify(group)}`);
      });
      browser.test.onMessage.addListener(async (msg, groupId) => {
        browser.test.assertEq("groupId", msg, "Expected message with groupId");
        await browser.test.assertRejects(
          browser.tabGroups.get(groupId),
          `No group with id: ${groupId}.`,
          "get() with groupId from private window should reject"
        );
        await browser.test.assertRejects(
          browser.tabGroups.update(groupId, {}),
          `No group with id: ${groupId}.`,
          "update() with groupId from private window should reject"
        );
        await browser.test.assertRejects(
          browser.tabGroups.move(groupId, { index: 0 }),
          `No group with id: ${groupId}.`,
          "move() with groupId from private window should reject"
        );
        browser.test.assertDeepEq(
          [],
          await browser.tabGroups.query({}),
          "query() does not see any tab groups from private browsing"
        );
        browser.test.sendMessage("done_part1");
      });
    }'''))
        with_access = self.load_extension(
            manifest={'permissions': ['tabGroups']},
            incognito_override='spanning',
            background=JS('''async function background() {
      let events = [];
      // The exact contents of these events are already covered by other unit
      // tests, so here we just check whether the events are fired, as a sanity
      // check against the events in extensionWithoutAccess.
      browser.tabGroups.onCreated.addListener(() => {
        events.push("onCreated");
      });
      browser.tabGroups.onMoved.addListener(() => {
        events.push("onMoved");
      });
      browser.tabGroups.onRemoved.addListener(() => {
        events.push("onRemoved");
      });
      browser.tabGroups.onUpdated.addListener(() => {
        events.push("onUpdated");
      });
      let window = await browser.windows.create({ incognito: true });
      let tab = await browser.tabs.create({ windowId: window.id });
      const groupOptions = {
        tabIds: tab.id,
        createProperties: { windowId: window.id },
      };
      // Create a group and immediately replace with a new group, so that we
      // can observe onRemoved for the initial group.
      await browser.tabs.group(groupOptions);
      let groupId = await browser.tabs.group(groupOptions);
      await browser.tabGroups.move(groupId, { index: 0 });
      await browser.tabGroups.update(groupId, { title: "Something else" });
      browser.test.onMessage.addListener(async msg => {
        browser.test.assertEq("finish_and_cleanup", msg, "Expected message");
        browser.test.assertDeepEq(
          ["onCreated", "onRemoved", "onCreated", "onMoved", "onUpdated"],
          events,
          "Expected tabGroups events"
        );
        await browser.windows.remove(window.id);
        browser.test.sendMessage("done_part2");
      });
      browser.test.sendMessage("test_groupId", groupId);
    }'''))
        without_access.startup()
        with_access.startup()
        without_access.send_message('groupId', with_access.await_message('test_groupId'))
        without_access.await_message('done_part1')
        with_access.send_message('finish_and_cleanup')
        with_access.await_message('done_part2')
        with_access.unload()
        without_access.unload()
