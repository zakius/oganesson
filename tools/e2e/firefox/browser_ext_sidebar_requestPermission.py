"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sidebar_requestPermission.js.

browser.test.withHandlingUserInput() needs a real gesture here: the test runs
the page's script as after a click in the sidebar, and the user clicks Allow in
the prompt. The rest of the add-on's code is Firefox's.
"""

from extension_test_utils import JS, FirefoxTest


class SidebarRequestPermissionTest(FirefoxTest):

    def test_sidebar_requestPermission_resolve(self):
        extension = self.load_extension(
            manifest={
                'sidebar_action': {
                    'default_panel': 'panel.html',
                    'browser_style': False,
                },
                'optional_permissions': ['tabs'],
            },
            use_addon_manager='temporary',
            files={
                'panel.html': '<meta charset="utf-8"><script src="panel.js"></script>',
                'panel.js': JS('''function () {
      browser.test.withHandlingUserInput = fn => fn();
      window.requestPermission = async () => {
        const success = await new Promise(resolve => {
          browser.test.withHandlingUserInput(() => {
            resolve(
              browser.permissions.request({
                permissions: ["tabs"],
              })
            );
          });
        });
        browser.test.assertTrue(
          success,
          "browser.permissions.request promise resolves"
        );
        browser.test.sendMessage("done");
      };
    }'''),
            })
        extension.startup()

        sidebar = self.browser.page(f'chrome-extension://{extension.id}/panel.html')
        sidebar.wait_loaded('the sidebar', gesture=False)
        sidebar.eval('void requestPermission()')

        self.allow_until_message(extension, 'done')
        extension.await_message('done')
        extension.unload()
