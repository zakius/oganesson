"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_scripting_permissions.html.

The add-ons' code is Firefox's, as it is. The hosts are a local server here
(head_mochitest.py).

Firefox's pref extensions.webextOptionalPermissionPrompts is off in its test,
so that permissions.request() asks nothing. This browser's prompt always
shows, and the user allows it (send_message_with_user_input()). For
*://example.com/*, which the Manifest V3 add-on's host_permissions already
give it here, there is none.
"""

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest


class ScriptingPermissionsTest(MochitestTest):

    def verify_register_content_scripts(self, manifest_version):
        extension = self.load_extension(
            manifest={
                'manifest_version': manifest_version,
                'permissions': ['scripting'],
                'host_permissions': ['*://example.com/*'],
                'optional_permissions': ['*://example.org/*'],
            },
            background=JS('''async function background() {
      browser.test.onMessage.addListener(async (msg, value) => {
        switch (msg) {
          case "grant-permission": {
            let granted = await new Promise(resolve => {
              browser.test.withHandlingUserInput(() => {
                resolve(browser.permissions.request(value));
              });
            });
            browser.test.assertTrue(granted, "permission request succeeded");
            browser.test.sendMessage("permission-granted");
            break;
          }
          default:
            browser.test.fail(`invalid message received: ${msg}`);
        }
      });

      await browser.scripting.registerContentScripts([
        {
          id: "script",
          js: ["script.js"],
          matches: [
            "*://example.com/*",
            "*://example.net/*",
            "*://example.org/*",
          ],
          persistAcrossSessions: false,
        },
      ]);

      browser.test.sendMessage("background-ready");
    }'''),
            files={
                'script.js': JS('''() => {
        browser.test.sendMessage(
          "script-ran",
          window.location.host + window.location.search
        );
      }'''),
            })

        extension.startup()
        extension.await_message('background-ready')

        if manifest_version > 2:
            self.send_message_with_user_input(
                extension, 'permission-granted',
                'grant-permission', {'origins': ['*://example.com/*']})

        # `example.net` is not declared in the list of `permissions`.
        tab_example_net = self.open_tab('https://example.net/')
        # `example.org` is listed in `optional_permissions`.
        tab_example_org = self.open_tab('https://example.org/')
        # `example.com` is listed in `permissions`.
        tab_example_com = self.open_tab('https://example.com/')

        value = extension.await_message('script-ran')
        self.check(value == 'example.com', f'expected: example.com, received: {value}')

        self.send_message_with_user_input(
            extension, 'permission-granted',
            'grant-permission', {'origins': ['*://example.org/*']})

        tab_example_org2 = self.open_tab('https://example.org/?2')

        value = extension.await_message('script-ran')
        self.check(value == 'example.org?2', f'expected: example.org?2, received: {value}')

        self.browser.close_target(tab_example_net)
        self.browser.close_target(tab_example_org)
        self.browser.close_target(tab_example_com)
        self.browser.close_target(tab_example_org2)

        extension.unload()

    def test_01_scripting_registerContentScripts_mv2(self):
        self.verify_register_content_scripts(manifest_version=2)

    def test_02_scripting_registerContentScripts_mv3(self):
        self.verify_register_content_scripts(manifest_version=3)
