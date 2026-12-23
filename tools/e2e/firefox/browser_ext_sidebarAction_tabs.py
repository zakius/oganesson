"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sidebarAction_tabs.js.

Firefox runs each test in a window with one tab: the port closes the browser's
other tabs first. The add-on's code is Firefox's, as it is.
"""

from extension_test_utils import JS, FirefoxTest
from harness import wait_for


class SidebarActionTabsTest(FirefoxTest):

    def test_01_sidebar_tab_query_bug_1340739(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
                'sidebar_action': {
                    'default_panel': 'sidebar.html',
                },
            },
            files={
                'sidebar.html': '''
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"/>
        <script src="sidebar.js"></script>
        </head>
        <body>
        A Test Sidebar
        </body></html>
      ''',
                'sidebar.js': JS('''function () {
        Promise.all([
          browser.tabs.query({}).then(tabs => {
            browser.test.assertEq(
              1,
              tabs.length,
              "got tab without currentWindow"
            );
          }),
          browser.tabs.query({ currentWindow: true }).then(tabs => {
            browser.test.assertEq(1, tabs.length, "got tab with currentWindow");
          }),
        ]).then(() => {
          browser.test.sendMessage("sidebar");
        });
      }'''),
            })

        tab = self.open_tab('about:blank')
        for target in self.browser.targets():
            if target['type'] == 'page' and target['id'] != tab.id:
                self.browser.browser_call('Target.closeTarget', targetId=target['id'])
        wait_for(lambda: len([t for t in self.browser.targets() if t['type'] == 'page']) == 1,
                 what='the other tabs to close')

        extension.startup()
        extension.await_message('sidebar')
        extension.unload()
