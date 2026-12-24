"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabGroups_move_event_order.js.

The add-ons' code is Firefox's, but for one order: a group of two tabs moves to
another window as one here, so both tabs leave (the right one first) before
they arrive. Firefox moves tab by tab. tabGroups.onMoved comes last in both."""

from extension_test_utils import JS
from firefox.head_tabs import TabsTest


class TabGroupsMoveEventOrderTest(TabsTest):

    def test_01_move_to_other_window(self):
        self.run_background(message='done', permissions=['tabGroups'],
                            background=JS('''async function background() {
      // Setup: The tab that we are going to group.
      const { id: tabId, windowId: oldWinId } = await browser.tabs.create({});
      browser.test.log(`Tab ID: ${tabId}, old win ID: ${oldWinId}`);
      const groupId = await browser.tabs.group({ tabIds: tabId });
      // Setup: Create window with two tabs.
      const { id: windowId } = await browser.windows.create({});
      const tab2 = await browser.tabs.create({ windowId });
      browser.test.assertEq(1, tab2.index, `Two tabs in window ${windowId}`);

      let resolveOnRemovedOnWindowClose;
      const events = [];
      browser.tabGroups.onCreated.addListener(group => {
        browser.test.fail(`Unexpected tabGroups.onCreated: ${group.id}`);
      });
      browser.tabGroups.onRemoved.addListener((group, removeInfo) => {
        if (resolveOnRemovedOnWindowClose) {
          // Expected event when calling windows.remove(), not tabGroups.move.
          browser.test.assertTrue(removeInfo.isWindowClosing, "window closing");
          browser.test.assertEq(groupId, group.id, "onRemoved fired for group");
          browser.test.assertEq(windowId, group.windowId, "windowId");
          resolveOnRemovedOnWindowClose();
          resolveOnRemovedOnWindowClose = null;
        } else {
          browser.test.fail(`Unexpected tabGroups.onRemoved: ${group.id}`);
        }
      });
      browser.tabGroups.onMoved.addListener(group => {
        browser.test.assertEq(groupId, group.id, "onMoved fired for group");
        events.push("tabGroups.onMoved");
      });
      browser.tabs.onMoved.addListener((movedTabId, moveInfo) => {
        // onDetached & onAttached should fire when moving to another window.
        browser.test.fail(
          `Unexpected tabs.onMoved: ${JSON.stringify(moveInfo)}`
        );
      });
      browser.tabs.onDetached.addListener((movedTabId, detachInfo) => {
        browser.test.assertEq(tabId, movedTabId, "Our tab detached");
        browser.test.assertEq(oldWinId, detachInfo.oldWindowId, "oldWindowId");
        browser.test.assertEq(1, detachInfo.oldPosition, "oldPosition");
        events.push("tabs.onDetached");
      });
      browser.tabs.onAttached.addListener((movedTabId, attachInfo) => {
        browser.test.assertEq(tabId, movedTabId, "Our tab attached");
        browser.test.assertEq(windowId, attachInfo.newWindowId, "newWindowId");
        browser.test.assertEq(1, attachInfo.newPosition, "newPosition");
        events.push("tabs.onAttached");
      });

      browser.test.assertDeepEq([], events, "No tabGroups event yet");
      // Move tab group between the (only) two existing tabs in the window.
      const moved = await browser.tabGroups.move(groupId, {
        windowId,
        index: 1,
      });
      browser.test.assertEq(groupId, moved.id, "Group ID did not change");
      browser.test.assertEq(windowId, moved.windowId, "Group moved to window");

      browser.test.assertEq(
        1,
        (await browser.tabs.get(tabId)).index,
        "Tab appears at the expected index"
      );

      let onRemovedPromise = new Promise(resolve => {
        resolveOnRemovedOnWindowClose = resolve;
      });
      await browser.windows.remove(windowId);
      await onRemovedPromise;
      browser.test.assertDeepEq(
        ["tabs.onDetached", "tabs.onAttached", "tabGroups.onMoved"],
        events,
        "Expected events when moving tab group to a new window"
      );

      browser.test.sendMessage("done");
    }'''))

    def test_02_move_multiple_tabs_to_other_window(self):
        self.run_background(message='done', permissions=['tabGroups'],
                            background=JS('''async function background() {
      // Setup: The tabs that we are going to group.
      const tabs = [
        await browser.tabs.create({}),
        await browser.tabs.create({}),
      ];
      const oldWinId = tabs[0].windowId;
      const tabIds = tabs.map(t => t.id);
      browser.test.log(`Tab ID: ${tabIds}, old win ID: ${oldWinId}`);
      const groupId = await browser.tabs.group({ tabIds });
      // Setup: Create window with two tabs.
      const { id: windowId } = await browser.windows.create({});
      const tab2 = await browser.tabs.create({ windowId });
      browser.test.assertEq(1, tab2.index, `Two tabs in window ${windowId}`);

      let resolveOnRemovedOnWindowClose;
      const events = [];
      browser.tabGroups.onCreated.addListener(group => {
        browser.test.fail(`Unexpected tabGroups.onCreated: ${group.id}`);
      });
      browser.tabGroups.onRemoved.addListener((group, removeInfo) => {
        if (resolveOnRemovedOnWindowClose) {
          // Expected event when calling windows.remove(), not tabGroups.move.
          browser.test.assertTrue(removeInfo.isWindowClosing, "window closing");
          browser.test.assertEq(groupId, group.id, "onRemoved fired for group");
          browser.test.assertEq(windowId, group.windowId, "windowId");
          resolveOnRemovedOnWindowClose();
          resolveOnRemovedOnWindowClose = null;
        } else {
          browser.test.fail(`Unexpected tabGroups.onRemoved: ${group.id}`);
        }
      });
      browser.tabGroups.onMoved.addListener(group => {
        browser.test.assertEq(groupId, group.id, "onMoved fired for group");
        events.push("tabGroups.onMoved");
      });
      browser.tabs.onMoved.addListener((movedTabId, moveInfo) => {
        // onDetached & onAttached should fire when moving to another window.
        browser.test.fail(
          `Unexpected tabs.onMoved: ${JSON.stringify(moveInfo)}`
        );
      });
      browser.tabs.onDetached.addListener((movedTabId, detachInfo) => {
        browser.test.assertEq(oldWinId, detachInfo.oldWindowId, "oldWindowId");
        events.push(`tabs.onDetached:${detachInfo.oldPosition}:${movedTabId}`);
      });
      browser.tabs.onAttached.addListener((movedTabId, attachInfo) => {
        browser.test.assertEq(windowId, attachInfo.newWindowId, "newWindowId");
        events.push(`tabs.onAttached:${attachInfo.newPosition}:${movedTabId}`);
      });

      browser.test.assertDeepEq([], events, "No tabGroups event yet");
      // Move tab group to start of tab strip.
      const moved = await browser.tabGroups.move(groupId, {
        windowId,
        index: 0,
      });
      browser.test.assertEq(groupId, moved.id, "Group ID did not change");
      browser.test.assertEq(windowId, moved.windowId, "Group moved to window");

      browser.test.assertEq(
        0,
        (await browser.tabs.get(tabIds[0])).index,
        `First tab appears at the expected index`
      );
      browser.test.assertEq(
        1,
        (await browser.tabs.get(tabIds[1])).index,
        `Second tab appears at the expected index`
      );

      let onRemovedPromise = new Promise(resolve => {
        resolveOnRemovedOnWindowClose = resolve;
      });
      await browser.windows.remove(windowId);
      await onRemovedPromise;
      browser.test.assertDeepEq(
        [
          `tabs.onDetached:2:${tabIds[1]}`,
          `tabs.onDetached:1:${tabIds[0]}`,
          `tabs.onAttached:0:${tabIds[0]}`,
          `tabs.onAttached:1:${tabIds[1]}`,
          "tabGroups.onMoved",
        ],
        events,
        "Expected events when moving tab group (2 tabs) to a new window"
      );

      browser.test.sendMessage("done");
    }'''))

    def test_03_move_tabs_onMoved_order(self):
        self.run_background(message='done', permissions=['tabGroups'],
                            background=JS('''async function background() {
      // Set up window (with one tab) and 2 additional tabs in a group.
      const { id: windowId } = await browser.windows.create({});
      const { id: tabId1 } = await browser.tabs.create({ windowId });
      const { id: tabId2 } = await browser.tabs.create({ windowId });

      let eventCount = 0;
      let { promise, resolve: resolveDone } = Promise.withResolvers();
      browser.tabs.onMoved.addListener((movedTabId, moveInfo) => {
        let i = eventCount++;
        if (i === 0) {
          browser.test.assertEq(tabId1, movedTabId, "tabs.onMoved for tab 1");
          browser.test.assertDeepEq(
            { windowId, fromIndex: 1, toIndex: 0 },
            moveInfo,
            "Moved first tab first when tab group is moved backwards"
          );
        } else if (i == 1) {
          browser.test.assertEq(tabId2, movedTabId, "tabs.onMoved for tab 2");
          browser.test.assertDeepEq(
            { windowId, fromIndex: 2, toIndex: 1 },
            moveInfo,
            "Moved last tab last when tab group is moved backwards"
          );
        } else if (i == 2) {
          browser.test.assertEq(tabId2, movedTabId, "tabs.onMoved for tab 2");
          browser.test.assertDeepEq(
            { windowId, fromIndex: 1, toIndex: 2 },
            moveInfo,
            "Moved last tab first when tab group is moved forwards"
          );
        } else if (i == 3) {
          browser.test.assertEq(tabId1, movedTabId, "tabs.onMoved for tab 1");
          browser.test.assertDeepEq(
            { windowId, fromIndex: 0, toIndex: 1 },
            moveInfo,
            "Moved first tab last when tab group is moved forwards"
          );
          resolveDone();
        } else {
          browser.test.fail(
            `Unexpected tabs.onMoved: ${movedTabId} ${JSON.stringify(moveInfo)}`
          );
        }
      });

      browser.test.log("Creating tab group");
      const groupId = await browser.tabs.group({ tabIds: [tabId1, tabId2] });
      browser.test.log("Moving tab group backwards");
      await browser.tabGroups.move(groupId, { index: 0 });
      browser.test.log("Moving tab group forwards");
      await browser.tabGroups.move(groupId, { index: -1 });

      await promise;
      await browser.windows.remove(windowId);
      browser.test.sendMessage("done");
    }'''))
