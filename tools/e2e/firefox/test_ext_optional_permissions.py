"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_optional_permissions.html.

The add-on's code is Firefox's, as it is. Firefox turns its permission prompt
off; here the user clicks Allow.
"""

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest
from firefox.head_permissions import visible_buttons


class OptionalPermissionsTest(MochitestTest):

    # This test case verifies that newly granted optional permissions are
    # propagated to all processes, especially preloaded processes.
    def test_optional_permissions_should_be_propagated(self):
        extension = self.load_extension(
            manifest={
                'permissions': [
                    'scripting',
                    '*://example.com/*',
                ],
                'optional_permissions': ['*://example.org/*'],
            },
            background=JS('''async function background() {
      browser.test.onMessage.addListener(async (msg, value) => {
        browser.test.assertEq("grant-permission", msg, "expected message");

        let granted = await new Promise(resolve => {
          browser.test.withHandlingUserInput(() => {
            resolve(browser.permissions.request(value));
          });
        });
        browser.test.assertTrue(granted, "permission request succeeded");
        browser.test.sendMessage("permission-granted");
      });

      await browser.scripting.registerContentScripts([
        {
          id: "script",
          js: ["script.js"],
          matches: ["*://example.com/*", "*://example.org/*"],
          persistAcrossSessions: false,
        },
      ]);

      browser.test.sendMessage("background-ready");
    }'''),
            files={
                'script.js': JS('''() => {
        browser.test.sendMessage("script-ran", window.location.host);
      }'''),
            })
        extension.startup()
        extension.await_message('background-ready')

        tab = self.open_tab('http://example.com/')
        self.is_(extension.await_message('script-ran'), 'example.com',
                 'expected host: example.com')
        self.browser.close_target(tab)

        extension.send_message('grant-permission', {'origins': ['*://example.org/*']})

        def granted():
            for button in visible_buttons(self, 'Allow'):
                self.browser.click_view(button)
            return any(message[0] == 'permission-granted' for message in extension.messages)
        self.wait_reports(granted, 'the permission')
        extension.await_message('permission-granted')

        tab = self.open_tab('https://example.org/')
        self.is_(extension.await_message('script-ran'), 'example.org',
                 'expected host: example.org')
        self.browser.close_target(tab)
        extension.unload()
