"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabGroups.js.

The add-ons' code is Firefox's, with Chromium's errors for a color that doesn't
exist and for a group that doesn't. gBrowser's steps (new tabs and windows,
addTabGroup(), a group's name and color) are GroupsHelper's calls."""

from extension_test_utils import JS
from firefox.head_tabs import TabsTest


class TabGroupsTest(TabsTest):

    def compare(self, group, ext, info):
        self.is_(ext['collapsed'], group['collapsed'], f'Collapsed ok - {info}')
        self.is_(ext['title'], group['title'], f'Title ok - {info}')
        self.is_(ext['color'], group['color'], f'Color ok - {info}')

    def load_ext(self, allow_private):
        """loadExt()"""
        extension = self.load_extension(
            manifest={'permissions': ['tabGroups']},
            incognito_override='spanning' if allow_private else None,
            background=JS('''function background() {
        browser.test.onMessage.addListener(async groupId => {
          try {
            let group = await browser.tabGroups.get(groupId);

            let color = browser.tabGroups.Color[group.color.toUpperCase()];
            browser.test.assertEq(group.color, color, "A known colour.");

            browser.test.sendMessage("group", group);
          } catch (e) {
            browser.test.sendMessage("error", e.message);
          }
        });
      }'''))
        extension.startup()
        return extension

    def test_01_get_private(self):
        helper = self.groups_helper()
        tab1 = helper.open_tab()
        group1 = helper.group([tab1])
        win2 = helper.open_window(incognito=True)
        group2 = helper.group([helper.open_tab(win2)])

        # Testing extension without private browsing access.
        ext1 = self.load_ext(False)
        ext1.send_message(group1['id'])
        self.compare(group1, ext1.await_message('group'), 'Ext 1 / group 1.')
        ext1.send_message(group2['id'])
        self.is_(ext1.await_message('error'), f'No group with id: {group2["id"]}', 'Expected error.')
        ext1.unload()

        # Testing extension with private browsing access.
        ext2 = self.load_ext(True)
        ext2.send_message(group1['id'])
        self.compare(group1, ext2.await_message('group'), 'Ext 2 / group 1.')
        ext2.send_message(group2['id'])
        self.compare(group2, ext2.await_message('group'), 'Ext 2 / group 2.')
        ext2.unload()

        helper.call('tabs', 'remove', tab1['id'])
        helper.call('windows', 'remove', win2)
        helper.unload()

    def test_02_update_onUpdated(self):
        helper = self.groups_helper()
        tab1, tab2 = helper.open_tab(), helper.open_tab()
        group1 = helper.group([tab1], color='red')
        group2 = helper.group([tab2], color='blue')
        helper.call('tabs', 'update', tab1['id'], {'active': True})

        ext = self.load_extension(
            manifest={'permissions': ['tabGroups']},
            background=JS('''async function background() {
      let [tab] = await browser.tabs.query({
        lastFocusedWindow: true,
        active: true,
      });

      let group = await browser.tabGroups.get(tab.groupId);
      browser.test.assertEq(tab.groupId, group.id, "Group id matches.");
      browser.test.assertEq(tab.windowId, group.windowId, "Window id ok.");

      browser.tabGroups.onCreated.addListener(group => {
        browser.test.sendMessage("created", group);
      });
      browser.tabGroups.onRemoved.addListener(group => {
        browser.test.sendMessage("removed", group);
      });

      browser.tabGroups.onUpdated.addListener(async updated => {
        let group = await browser.tabGroups.get(updated.id);
        browser.test.assertDeepEq(updated, group, "It's the same group.");
        browser.test.sendMessage("updated", updated);
      });

      browser.test.assertThrows(
        () => browser.tabGroups.update(1e9, { color: "magenta" }),
        /Error processing color: Invalid enumeration value "magenta"/,
        "Magenta is not a real color."
      );

      await browser.test.assertRejects(
        browser.tabGroups.update(1e9, { title: "blah" }),
        "No group with id: 1000000000",
        "Invalid group id rejects."
      );

      browser.test.onMessage.addListener((_msg, update) => {
        browser.tabGroups.update(group.id, update);
      });
      browser.test.sendMessage("group", group);
    }'''))
        ext.startup()
        first = ext.await_message('group')
        self.compare(group1, first, 'Initial group.')

        # Updating group1 using extension api.
        for change, info in (({'collapsed': True}, 'After collapsing 1.'),
                             ({'collapsed': False}, 'After expanding 1.'),
                             ({'color': 'grey'}, 'After coloring 1.'),
                             ({'title': 'First'}, 'After naming 1.')):
            ext.send_message('update', change)
            first.update(change)
            self.compare(first, ext.await_message('updated'), info)

        # Creating a new group does not trigger onUpdated event.
        tab3 = helper.open_tab()
        helper.group([tab3])
        ext.await_message('created')

        # Closing tab1, and thus its group, does not trigger onUpdated.
        helper.call('tabs', 'remove', tab1['id'])
        ext.await_message('removed')

        # Updating group2 from outside of the extension.
        for change, info in (({'collapsed': True}, 'After collapsing 2.'),
                             ({'color': 'pink'}, 'After coloring 2.'),
                             ({'title': 'Second'}, 'After naming 2.')):
            group2 = helper.call('tabGroups', 'update', group2['id'], change)
            second = ext.await_message('updated')
            self.compare(group2, second, info)
        self.assertNotEqual(first['id'], second['id'], 'Groups have different ids.')
        self.is_(first['windowId'], second['windowId'], 'Groups in the same window.')

        ext.unload()
        helper.call('tabs', 'remove', [tab2['id'], tab3['id']])
        helper.unload()
