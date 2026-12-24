"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_onUpdated_groupId.js.

The add-ons' code is Firefox's. Left out: the first event of the pinned tab.
Firefox opens a tab with tabs.create({pinned: true}) and pins it then, which
gives {pinned: true}; here the tab opens pinned, as its onCreated says."""

from extension_test_utils import JS
from firefox.head_tabs import TabsTest


class TabsOnUpdatedGroupIdTest(TabsTest):

    def test_01_onUpdated_when_grouping_and_ungrouping(self):
        self.run_background(message='done', background=JS('''async function background() {
      const changes = [];
      browser.tabs.onUpdated.addListener(
        (tabId, changeInfo, tab) => {
          browser.test.assertEq(
            changeInfo.groupId,
            tab.groupId,
            "changeInfo.groupId matches tab.groupId"
          );
          changes.push(changeInfo);
        },
        { properties: ["groupId"] }
      );

      const { id: tabId } = await browser.tabs.create({});
      const groupId1 = await browser.tabs.group({ tabIds: [tabId] });
      await browser.tabs.ungroup(tabId);
      const groupId2 = await browser.tabs.group({ tabIds: [tabId] });
      await browser.tabs.remove(tabId);

      browser.test.assertDeepEq(
        [{ groupId: groupId1 }, { groupId: -1 }, { groupId: groupId2 }],
        changes,
        "Observed tabs.onUpdated events after group(), ungroup() and group()"
      );

      browser.test.sendMessage("done");
    }'''))

    def test_02_onUpdated_when_grouping_and_regrouping(self):
        self.run_background(message='done', background=JS('''async function background() {
      const changes = [];
      browser.tabs.onUpdated.addListener(
        (tabId, changeInfo, tab) => {
          browser.test.assertEq(
            changeInfo.groupId,
            tab.groupId,
            "changeInfo.groupId matches tab.groupId"
          );
          changes.push(changeInfo);
        },
        { properties: ["groupId"] }
      );

      const { id: tabId } = await browser.tabs.create({});
      const groupId1 = await browser.tabs.group({ tabIds: [tabId] });
      const groupId2 = await browser.tabs.group({ tabIds: [tabId] });
      const groupId3 = await browser.tabs.group({ tabIds: [tabId] });
      await browser.tabs.remove(tabId);

      browser.test.assertDeepEq(
        [{ groupId: groupId1 }, { groupId: groupId2 }, { groupId: groupId3 }],
        changes,
        "Observed tabs.onUpdated events after group() and regrouping repeatedly"
      );

      browser.test.sendMessage("done");
    }'''))

    def test_03_onUpdated_when_grouping_pinned_tab(self):
        self.run_background(message='done', background=JS('''async function background() {
      const changes = [];
      browser.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
        if (changeInfo.groupId) {
          browser.test.assertEq(
            changeInfo.groupId,
            tab.groupId,
            "changeInfo.groupId matches tab.groupId"
          );
          changes.push(changeInfo);
        } else if (changeInfo.pinned != null) {
          changes.push(changeInfo);
        }
      });

      const { id: tabId } = await browser.tabs.create({ pinned: true });
      const groupId = await browser.tabs.group({ tabIds: [tabId] });
      await browser.tabs.remove(tabId);

      browser.test.assertDeepEq(
        [{ pinned: false }, { groupId: groupId }],
        changes,
        "Observed tabs.onUpdated events after group() of pinned tab"
      );
      browser.test.sendMessage("done");
    }'''))
