"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sidebarAction_tabs.js.

Firefox's sidebar opens as the add-on installs, in a window with one tab. Here
the add-on opens it from a page of its own in the browser's only tab, as it
has no background. The add-on's code is Firefox's, as it is.
"""

from extension_test_utils import JS, FirefoxTest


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

        extension.startup()
        tab = self.open_tab(f'chrome-extension://{extension.id}/manifest.json')
        for target in self.browser.targets():
            if target['type'] == 'page' and target['id'] != tab.id:
                self.browser.browser_call('Target.closeTarget', targetId=target['id'])
        tab.eval("""new Promise(resolve => (function check() {
            browser.tabs.query({}).then(tabs => tabs.length == 1 ? resolve() : setTimeout(check, 50));
        })())""")
        tab.eval('browser.sidebarAction.open()')
        extension.await_message('sidebar')
        # The add-on's page in the only tab goes with the add-on.
        self.browser.new_tab('about:blank').close()
        extension.unload()
