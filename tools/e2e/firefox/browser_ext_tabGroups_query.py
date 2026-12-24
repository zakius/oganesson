"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabGroups_query.js.

The add-ons' code is Firefox's, with Chromium's errors for wrong parameters.
gBrowser's steps are GroupsHelper's calls.

Left out: the groups of the current window (-2) for an add-on without access to
the private window in front. Firefox finds none; here the current window is
then the last one that the add-on may see."""

from extension_test_utils import JS
from firefox.head_tabs import TabsTest


class TabGroupsQueryTest(TabsTest):

    def load_ext(self, allow_private=False):
        """loadExt()"""
        extension = self.load_extension(
            manifest={'permissions': ['tabGroups']},
            incognito_override='spanning' if allow_private else None,
            background=JS('''async function background() {
        let [tab] = await browser.tabs.query({
          lastFocusedWindow: true,
          active: true,
        });
        browser.test.onMessage.addListener(async (_msg, tests) => {
          for (let { query, expected } of tests) {
            let groups = await browser.tabGroups.query(query);
            let titles = groups.map(group => group.title);
            browser.test.assertEq(
              expected.map(e => String(e)).join(),
              titles.sort().join(),
              `Expected groups for query - ${JSON.stringify(query)}`
            );
          }
          browser.test.sendMessage("done");
        });
        browser.test.sendMessage("windowId", tab.windowId);
      }'''))
        extension.startup()
        return extension

    def run_tests(self, extension, *tests):
        extension.send_message('runTests', [{'query': query, 'expected': expected}
                                            for query, expected in tests])
        extension.await_message('done')

    def test_01_query(self):
        helper = self.groups_helper()
        ext = self.load_ext()
        window_id = ext.await_message('windowId')

        tabs, groups = [], []
        for i, color in enumerate(('red', 'blue', 'red', 'pink', 'green')):
            tabs.append(helper.open_tab(window_id))
            groups.append(helper.group(tabs[-1:], color=color, title=str(i)))
        for group in groups[2:4]:
            helper.call('tabGroups', 'update', group['id'], {'collapsed': True})

        win2 = helper.open_window()
        tab5, tab6 = helper.open_tab(win2), helper.open_tab(win2)
        group5 = helper.group([tab5], title='5', color='red')
        helper.group([tab6], title='6', color='grey', collapsed=True)

        self.run_tests(
            ext,
            ({}, [0, 1, 2, 3, 4, 5, 6]),
            ({'collapsed': True}, [2, 3, 6]),
            ({'collapsed': False}, [0, 1, 4, 5]),
            ({'color': 'red'}, [0, 2, 5]),
            ({'color': 'grey'}, [6]),
            ({'title': '4'}, [4]),
            ({'title': '*'}, [0, 1, 2, 3, 4, 5, 6]),
            ({'title': ''}, []),
            ({'windowId': window_id}, [0, 1, 2, 3, 4]),
            ({'windowId': -2}, [5, 6]),
            ({'windowId': 1000000000}, []),
            ({'collapsed': True, 'color': 'red'}, [2]),
            ({'color': 'red', 'windowId': window_id}, [0, 2]))

        helper.call('tabGroups', 'update', groups[3]['id'], {'title': 'Foo 3'})
        helper.call('tabGroups', 'update', group5['id'], {'title': 'FooBar 5'})

        win3 = helper.open_window(incognito=True)
        helper.group([helper.open_tab(win3)], title='FooBaz 7')
        ext2 = self.load_ext(True)
        window_id = ext2.await_message('windowId')
        self.is_(window_id, win3, 'the private window is in front')

        # Extension without private browsing shouldn't see group7 from win3.
        self.run_tests(ext,
                       ({'title': 'Foo*'}, ['Foo 3', 'FooBar 5']),
                       ({'windowId': window_id}, []))
        # Extension with private browsing access should see group7 from win3.
        self.run_tests(ext2,
                       ({'title': 'Foo*'}, ['Foo 3', 'FooBar 5', 'FooBaz 7']),
                       ({'windowId': window_id}, ['FooBaz 7']),
                       ({'windowId': -2}, ['FooBaz 7']))

        helper.call('tabs', 'remove', [tab['id'] for tab in tabs])
        helper.call('windows', 'remove', win2)
        helper.call('windows', 'remove', win3)
        ext.unload()
        ext2.unload()
        helper.unload()

    def test_02_query_validation(self):
        self.run_background(message='done', permissions=['tabGroups'],
                            background=JS('''async function background() {
      browser.test.assertThrows(
        () => browser.tabGroups.query(),
        /Incorrect argument types for tabGroups.query./,
        "tabGroups.query() requires queryInfo parameter"
      );
      browser.test.assertThrows(
        () => browser.tabGroups.query({ color: "gray" }),
        /Error processing color: Invalid enumeration value "gray"/,
        "tabGroups.query() does not accept unrecognized color values"
      );
      browser.test.assertThrows(
        () => browser.tabGroups.query({ windowId: -3 }),
        /Error processing windowId: Integer -3 is too small/,
        "tabGroups.query() does not accept windowId below -2"
      );
      browser.test.sendMessage("done");
    }'''))
