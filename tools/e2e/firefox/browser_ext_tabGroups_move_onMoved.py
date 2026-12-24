"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabGroups_move_onMoved.js.

The add-on's code is Firefox's. gBrowser's steps are GroupsHelper's calls, and
the error for a move out of a private window is Chromium's. Groups whose tabs
close one by one go in the order in which their last tabs close; Firefox tells
of them in the order in which they were made.

Left out: replaceGroupWithWindow(), what Firefox's menu of a group does."""

from extension_test_utils import JS
from firefox.head_tabs import TabsTest


class TabGroupsMoveOnMovedTest(TabsTest):

    def test_01_move_onMoved(self):
        helper = self.groups_helper()
        tabs = [helper.open_tab() for _ in range(9)]
        group = helper.group(tabs[-2:])
        gid = group['id']

        ext = self.load_extension(
            manifest={'permissions': ['tabGroups']},
            incognito_override='spanning',
            background=JS('''async function background() {
        browser.tabGroups.onCreated.addListener(group => {
          browser.test.sendMessage("created", group);
        });
        browser.tabGroups.onRemoved.addListener((group, removeInfo) => {
          let removed = { gid: group.id };
          if (removeInfo.isWindowClosing) {
            removed.isWindowClosing = true;
          }
          browser.test.sendMessage("removed", removed);
        });
        browser.tabGroups.onMoved.addListener(moved => {
          browser.test.sendMessage("moved", moved);
        });
        browser.test.onMessage.addListener(async (groupId, moveProps) => {
          try {
            let group = await browser.tabGroups.move(groupId, moveProps);
            browser.test.sendMessage("done", group);
          } catch (e) {
            browser.test.sendMessage("error", e.message);
          }
        });
        let [tab] = await browser.tabs.query({
          lastFocusedWindow: true,
          active: true,
        });
        browser.test.sendMessage("windowId", tab.windowId);
      }'''))
        ext.startup()
        window_id = ext.await_message('windowId')

        def tabs_now():
            return helper.call('tabs', 'query', {'windowId': window_id})

        first, last = (tab['id'] for tab in tabs[-2:])
        self.is_(tabs_now()[-1]['id'], last, "Group's last tab is last.")
        # The index, where it puts the group, and whether that moves it.
        for index, start, moves in ((6, 6, True), (3, 3, True), (3, 3, False), (-1, 8, True),
                                    (-1, 8, False), (0, 0, True), (0, 0, False)):
            ext.send_message(gid, {'index': index})
            ext.await_message('done')
            if moves:
                ext.await_message('moved')
            self.is_([tab['id'] for tab in tabs_now()[start:start + 2]], [first, last],
                     f'Group at {start} by index {index}.')

        # Create a large second group, and remove tabs in order.
        group4 = helper.group(tabs_now()[5:])
        self.is_(ext.await_message('created')['id'], group4['id'], 'Correct group 4 created event.')
        for tab in tabs:
            helper.call('tabs', 'remove', tab['id'])
        self.is_(ext.await_message('removed'), {'gid': group4['id']}, 'Correct group 4 removed event.')
        self.is_(ext.await_message('removed'), {'gid': gid}, 'Correct group 1 removed event.')

        # Test moving a group from a non-private to a private window.
        win2 = helper.open_window(incognito=True)
        gid2 = helper.group([helper.open_tab(win2)])['id']
        self.is_(ext.await_message('created')['id'], gid2, 'Correct group 2 create event.')
        ext.send_message(gid2, {'index': 0, 'windowId': window_id})
        self.is_(ext.await_message('error'),
                 'Tabs can only be moved between windows in the same profile.', 'the error')
        helper.call('windows', 'remove', win2)
        self.is_(ext.await_message('removed'), {'gid': gid2, 'isWindowClosing': True},
                 'onRemoved for closed window containing group 2')

        # Test moving a group to another window.
        win3 = helper.open_window()
        tab3 = helper.open_tab(win3)
        gid3 = helper.group([tab3])['id']
        self.is_(ext.await_message('created')['id'], gid3, 'Correct group 3 create event.')
        ext.send_message(gid3, {'index': 0, 'windowId': window_id})
        ext.await_message('done')
        self.is_(ext.await_message('moved')['id'], gid3, 'onMoved fired after moving to another window')

        # Add and remove a tab group, so that if onCreated/onRemoved was
        # unexpectedly fired by the move above, that we will see (unexpected)
        # gid3 instead of (expected) gid5.
        tab5 = helper.open_tab(win3)
        gid5 = helper.group([tab5])['id']
        self.is_(ext.await_message('created')['id'], gid5, 'Correct group 5 create event.')
        helper.call('tabs', 'remove', tab5['id'])
        self.is_(ext.await_message('removed'), {'gid': gid5}, 'Correct group 5 removed event.')

        helper.call('windows', 'remove', win3)
        helper.call('tabs', 'remove', tab3['id'])
        self.is_(ext.await_message('removed'), {'gid': gid3}, 'Correct group 3 removed event.')

        ext.unload()
        helper.unload()
