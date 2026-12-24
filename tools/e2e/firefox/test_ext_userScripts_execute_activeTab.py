"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_userScripts_execute_activeTab.html.

The add-ons' code is Firefox's, as it is. https://test1.example.com/ is a
local server here, and clickBrowserAction() a real click on the add-on's
toolbar button (head_mochitest.py). The button has no popup, so there is none
to close.

Firefox's pref extensions.originControls.grantByDefault is off in its test:
the add-on gets its host permissions only on a click. Here the user chooses
that for the add-on in chrome://extensions ("On click"). The user turns on
"Allow User Scripts" there first (head_userScripts.py).
"""

from extension_test_utils import JS
from firefox.head_contentscript import set_site_access
from firefox.head_mochitest import MochitestTest
from firefox.head_userScripts import load_user_scripts_extension


class UserScriptsExecuteActiveTabTest(MochitestTest):

    def verify_execute_active_tab(self, permissions, host_permissions):
        extension = load_user_scripts_extension(self, {
            'action': {},
            'permissions': permissions,
            'host_permissions': host_permissions,
        }, background=JS(r'''function background() {
      async function userScriptsExecute(options) {
        await new Promise(resolve => {
          browser.test.withHandlingUserInput(() => {
            resolve(
              browser.permissions.request({ permissions: ["userScripts"] })
            );
          });
        });

        return browser.userScripts.execute(options);
      }

      browser.action.onClicked.addListener(async tab => {
        const results = await userScriptsExecute({
          target: { tabId: tab.id },
          js: [{ code: "document.title" }],
        });

        browser.test.assertEq(
          1,
          results.length,
          "got expected number of results"
        );
        browser.test.assertEq(
          "file sample",
          results[0].result,
          "got the expected title"
        );
        browser.test.assertEq(
          0,
          results[0].frameId,
          "got the expected frameId"
        );

        browser.test.sendMessage("execute-script");
      });

      browser.test.onMessage.addListener(async msg => {
        switch (msg) {
          case "reload-and-execute": {
            const tabs = await browser.tabs.query({ active: true });
            const tabId = tabs[0].id;

            let promiseTabLoad = new Promise(resolve => {
              browser.tabs.onUpdated.addListener(
                function listener(updatedTabId, changeInfo) {
                  browser.test.assertEq(
                    tabId,
                    updatedTabId,
                    "got expected tabId"
                  );

                  if (
                    tabId === updatedTabId &&
                    changeInfo.status === "complete"
                  ) {
                    browser.tabs.onUpdated.removeListener(listener);
                    resolve();
                  }
                }
              );
            });

            await browser.tabs.reload();
            await promiseTabLoad;

            await browser.test.assertRejects(
              userScriptsExecute({
                target: { tabId },
                js: [{ code: '"Unexpected execution";' }],
              }),
              "Missing host permission for the tab",
              "expected host permission error"
            );

            browser.test.sendMessage("execute-script-after-reload");

            break;
          }
          default:
            browser.test.fail(`invalid message received: ${msg}`);
        }
      });

      browser.test.sendMessage("background-ready");
    }'''))

        tab = self.open_tab('https://test1.example.com/tests/toolkit/components/extensions/test/mochitest/file_sample.html')

        extension.startup()
        extension.await_message('background-ready')

        if host_permissions:
            set_site_access(self, extension, 'ON_CLICK')
        self.click_browser_action(extension, tab)
        extension.await_message('execute-script')

        extension.send_message('reload-and-execute')
        extension.await_message('execute-script-after-reload')

        extension.unload()

        self.browser.close_target(tab)

    # Test userScripts.execute works with standard activeTab permission.
    def test_01_execute_activeTab_permission(self):
        self.verify_execute_active_tab(['activeTab'], [])

    # Test userScripts.execute works with automatic activeTab granted from
    # optional host permissions.
    def test_02_execute_activeTab_automatic_originControls(self):
        self.verify_execute_active_tab([], ['*://test1.example.com/*'])
