"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_permissions_optional_only.js.

The add-ons' code is Firefox's, as it is. optionalPermissionsPromptHandler is
the user, who clicks Allow in the prompt. Chromium lets a Manifest V3 add-on
have userScripts as a required permission, so that task's contains() check
fails there.

Left out: the prompt for userScripts, which Chromium grants without one (its
safeguard is the user's switch in the add-on's details); Gecko's Extension
object (hasPermission()), and the console message of Firefox's manifest reader.
"""

from extension_test_utils import JS, FirefoxTest
from firefox.head_permissions import request


class PermissionsOptionalOnlyTest(FirefoxTest):

    def optional_only_permission_in_permissions(self, manifest_version):
        extension = self.load_extension(
            manifest={
                'manifest_version': manifest_version,
                'permissions': ['userScripts', 'webNavigation'],
            },
            background=JS('''function background() {
      browser.test.onMessage.addListener(async msg => {
        if (msg === "check_permissions") {
          browser.test.assertEq(
            await browser.permissions.contains({
              permissions: ["userScripts"],
            }),
            false,
            "Optional-only permission not granted when in permissions[]."
          );
          browser.test.assertTrue(
            browser.webNavigation,
            "Other permission unaffected by refusal of optional-only permission"
          );
          browser.test.sendMessage("check_permissions:done");
          return;
        }
        if (msg === "request") {
          await browser.test.assertRejects(
            browser.permissions.request({ permissions: ["userScripts"] }),
            "Cannot request permission userScripts since it was not declared in optional_permissions",
            "Cannot request permission not listed in optional_permissions"
          );
          browser.test.sendMessage("request:done");
          return;
        }
        browser.test.fail(`Unexpected message: ${msg}`);
      });
    }'''))
        extension.startup()

        extension.send_message('check_permissions')
        extension.await_message('check_permissions:done')

        _, prompted = request(self, extension, 'request:done', 'request')
        self.is_(prompted, False, 'Should not be prompted')
        extension.unload()

    def test_01_optional_only_permission_in_permissions_mv2(self):
        self.optional_only_permission_in_permissions(2)

    def test_02_optional_only_permission_in_permissions_mv3(self):
        self.optional_only_permission_in_permissions(3)

    def test_03_optional_only_in_optional_permissions_mv3(self):
        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
                'optional_permissions': ['userScripts'],
            },
            background=JS('''function background() {
      browser.runtime.onInstalled.addListener(async () => {
        browser.test.assertEq(
          await browser.permissions.contains({ permissions: ["userScripts"] }),
          false,
          "Optional-only permission not granted at first."
        );
        browser.test.sendMessage("installed");
      });
      browser.test.onMessage.addListener(async msg => {
        browser.test.assertEq("request", msg);
        let granted = await browser.permissions.request({
          permissions: ["userScripts"],
        });
        browser.test.sendMessage("request:result", granted);
      });
    }'''))
        extension.startup()
        extension.await_message('installed')

        granted, _ = request(self, extension, 'request:result', 'request')
        self.is_(granted, True, 'Granted when approved')
        extension.unload()

    def test_04_at_most_one_optional_only_permission_in_request(self):
        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
                'optional_permissions': [
                    # Note: cookies permission does not have a permission warning.
                    'cookies',
                    # Optional-only permission:
                    'userScripts',
                    # Regular permission with warning:
                    'webNavigation',
                ],
                'host_permissions': [
                    # Host permission with warning:
                    'https://example.com/*',
                ],
            },
            background=JS('''async function background() {
        const ERROR_ONLY_ONE_PERM_ALLOWED =
          "Cannot request permission userScripts with another permission";

        async function testPermissionsRequest(permissions) {
          return new Promise(resolve => {
            browser.test.withHandlingUserInput(() =>
              resolve(browser.permissions.request(permissions))
            );
          });
        }

        await browser.test.assertRejects(
          testPermissionsRequest({
            permissions: ["webNavigation", "userScripts"],
          }),
          ERROR_ONLY_ONE_PERM_ALLOWED,
          "Should reject regular permission + optional-only permission"
        );

        await browser.test.assertRejects(
          testPermissionsRequest({ permissions: ["userScripts", "cookies"] }),
          ERROR_ONLY_ONE_PERM_ALLOWED,
          "Should reject optional-only permission + permission without warning"
        );

        // The UI logic (isUserScriptsRequest in ExtensionsUI.sys.mjs) assumes
        // that "userScripts" is the only permission if present in a permission
        // request, which the checks here confirm.
        await browser.test.assertRejects(
          testPermissionsRequest({
            permissions: ["userScripts", "webNavigation"],
          }),
          ERROR_ONLY_ONE_PERM_ALLOWED,
          "Should reject optional-only permissions + regular permission"
        );

        await browser.test.assertRejects(
          testPermissionsRequest({
            permissions: ["userScripts"],
            origins: ["https://example.com/*"],
          }),
          ERROR_ONLY_ONE_PERM_ALLOWED,
          "Should reject optional-only permission + host permission"
        );

        await browser.test.assertRejects(
          // In theory we could detect that the same permission is listed twice
          // and recognize that it will only generate one permission warning.
          // Our implementation does not deduplicate, and there is no reason
          // for supporting it, so we just reject it.
          testPermissionsRequest({
            permissions: ["userScripts", "userScripts"],
          }),
          ERROR_ONLY_ONE_PERM_ALLOWED,
          "Should reject optional-only permission if it is listed twice"
        );

        browser.test.sendMessage("done");
      }'''))
        extension.startup()
        extension.await_message('done')
        extension.unload()

    def test_05_at_most_one_optional_only_permission_in_request_with_data_collection(self):
        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
                'optional_permissions': [
                    # Optional-only permission:
                    'userScripts',
                ],
                'browser_specific_settings': {
                    'gecko': {
                        'data_collection_permissions': {
                            'optional': ['technicalAndInteraction'],
                        },
                    },
                },
            },
            background=JS('''async function background() {
        async function testPermissionsRequest(permissions) {
          return new Promise(resolve => {
            browser.test.withHandlingUserInput(() =>
              resolve(browser.permissions.request(permissions))
            );
          });
        }

        await browser.test.assertRejects(
          testPermissionsRequest({
            permissions: ["userScripts"],
            data_collection: ["technicalAndInteraction"],
          }),
          "Cannot request permission userScripts with another permission",
          "Should reject data collection permission + optional-only permission"
        );

        browser.test.sendMessage("done");
      }'''))
        extension.startup()
        extension.await_message('done')
        extension.unload()
