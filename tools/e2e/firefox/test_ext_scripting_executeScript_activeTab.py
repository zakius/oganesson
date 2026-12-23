"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_scripting_executeScript_activeTab.html.

The add-ons' code is Firefox's, as it is. https://test1.example.com/ is a
local server here, and clickBrowserAction() a real click on the add-on's
toolbar button (head_mochitest.py). The button has no popup, so there is none
to close.

Firefox's pref extensions.originControls.grantByDefault is off in its test:
the add-on gets its host permissions only on a click. Here the user chooses
that for the add-on in chrome://extensions ("On click",
withhold_host_permissions()).
"""

import json

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest
from harness import wait_for


class ScriptingExecuteScriptActiveTabTest(MochitestTest):

    def make_extension(self, manifest=None, **other_props):
        return self.load_extension(
            manifest={'manifest_version': 3, 'action': {}, **(manifest or {})},
            **other_props)

    def withhold_host_permissions(self, extension):
        """The user's "On click" for the add-on's site access."""
        page = self.browser.new_tab('chrome://extensions')
        try:
            wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
            page.eval('chrome.developerPrivate.updateExtensionConfiguration('
                      f'{{extensionId: {json.dumps(extension.id)}, hostAccess: "ON_CLICK"}})')
        finally:
            self.browser.close_target(page)

    def verify_execute_script_active_tab(self, permissions, host_permissions):
        extension = self.make_extension(
            manifest={
                'permissions': ['scripting', *permissions],
                'host_permissions': host_permissions,
            },
            background=JS('''function background() {
      browser.action.onClicked.addListener(async tab => {
        const results = await browser.scripting.executeScript({
          target: { tabId: tab.id },
          func: () => document.title,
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
              browser.tabs.onUpdated.addListener(function listener(updatedTabId, changeInfo) {
                browser.test.assertEq(tabId, updatedTabId, "got expected tabId");

                if (tabId === updatedTabId && changeInfo.status === "complete") {
                  browser.tabs.onUpdated.removeListener(listener);
                  resolve();
                }
              });
            });

            await browser.tabs.reload();
            await promiseTabLoad;

            await browser.test.assertRejects(
              browser.scripting.executeScript({
                target: { tabId },
                func: () => {
                  browser.test.fail("Unexpected execution");
                },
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
            self.withhold_host_permissions(extension)
        self.click_browser_action(extension, tab)
        extension.await_message('execute-script')

        extension.send_message('reload-and-execute')
        extension.await_message('execute-script-after-reload')

        extension.unload()

        self.browser.close_target(tab)

    # Test executeScript works with the standard activeTab permission.
    def test_01_executeScript_activeTab_permission(self):
        self.verify_execute_script_active_tab(['activeTab'], [])

    # Test executeScript works with automatic activeTab granted from optional
    # host permissions.
    def test_02_executeScript_activeTab_automatic_originControls(self):
        self.verify_execute_script_active_tab([], ['*://test1.example.com/*'])
