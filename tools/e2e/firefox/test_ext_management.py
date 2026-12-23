"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_management.js.

The add-ons' code is Firefox's, but for getAll()'s count, which leaves out
uBlock Origin: this browser comes with it. An add-on's `id` in management's
answers is this browser's, as runtime.id is; get() takes the Gecko ID too, and
the test asks with it. Firefox turns its permission prompt off; here the user
clicks Allow. terminateBackground() is the event page stopping when idle, quick
with EVENT_PAGE_ARGS.

management.install(), which test_management_permission looks for, installs
themes in Firefox, and isn't here: that check fails.

Left out: assertPersistentListeners(), which reads Gecko's primed listeners;
the restart of the add-on manager between the install and the removal, since a
restart of the browser is what installs an add-on again here; and
test_management_unregister_listener, a look at Gecko's AddonManager.
"""

from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest
from harness import UBO

ID1 = 'get_all_test1@tests.mozilla.com'
ID2 = 'get_all_test2@tests.mozilla.com'


def manifest_of(id):
    """getManifest()."""
    return {
        'browser_specific_settings': {
            'gecko': {
                'id': id,
            },
        },
        'name': id,
        'version': '1.0',
        'short_name': id,
        'permissions': ['management'],
    }


class ManagementTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)

    def test_01_management_permission(self):
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {
                    'gecko': {
                        'id': 'management@test',
                    },
                },
                'optional_permissions': ['management'],
            },
            background=JS('''async function background() {
    const permObj = { permissions: ["management"] };

    let hasPerm = await browser.permissions.contains(permObj);
    browser.test.assertTrue(!hasPerm, "does not have management permission");
    browser.test.assertTrue(
      !!browser.management,
      "management namespace exists"
    );
    // These require permission
    let requires_permission = [
      "getAll",
      "get",
      "install",
      "setEnabled",
      "onDisabled",
      "onEnabled",
      "onInstalled",
      "onUninstalled",
    ];

    async function testAvailable() {
      // These are always available regardless of permission.
      for (let fn of ["getSelf", "uninstallSelf"]) {
        browser.test.assertTrue(
          !!browser.management[fn],
          `management.${fn} exists`
        );
      }

      let hasPerm = await browser.permissions.contains(permObj);
      for (let fn of requires_permission) {
        browser.test.assertEq(
          hasPerm,
          !!browser.management[fn],
          `management.${fn} does not exist`
        );
      }
    }

    await testAvailable();

    browser.test.onMessage.addListener(async () => {
      browser.test.log("test with permission");

      // get permission
      await browser.permissions.request(permObj);
      let hasPerm = await browser.permissions.contains(permObj);
      browser.test.assertTrue(
        hasPerm,
        "management permission.request accepted"
      );
      await testAvailable();

      browser.management.onInstalled.addListener(() => {
        browser.test.fail("onInstalled listener invoked");
      });

      browser.test.log("test without permission");
      // remove permission
      await browser.permissions.remove(permObj);
      hasPerm = await browser.permissions.contains(permObj);
      browser.test.assertFalse(
        hasPerm,
        "management permission.request removed"
      );
      await testAvailable();

      browser.test.sendMessage("done");
    });

    browser.test.sendMessage("started");
  }'''),
            use_addon_manager='temporary')

        extension.startup()
        extension.await_message('started')
        self.send_message_with_user_input(extension, 'done', 'request')

        # Verify the onInstalled listener does not get used.
        # The listener will make the test fail if fired.
        ext2 = self.load_extension(
            manifest={
                'browser_specific_settings': {
                    'gecko': {
                        'id': 'on-installed@test',
                    },
                },
                'optional_permissions': ['management'],
            },
            use_addon_manager='temporary')
        ext2.startup()
        ext2.unload()
        extension.unload()

    def test_02_management_getAll(self):
        extension1 = self.load_extension(manifest=manifest_of(ID1),
                                         use_addon_manager='temporary')
        extension2 = self.load_extension(
            manifest=manifest_of(ID2),
            background=JS('''async function background() {
      browser.test.onMessage.addListener(async (msg, id) => {
        let addon = await browser.management.get(id);
        browser.test.sendMessage("addon", addon);
      });

      let addons = await browser.management.getAll();
      addons = addons.filter(addon => addon.id !== "%s");
      browser.test.assertEq(
        2,
        addons.length,
        "management.getAll returned correct number of add-ons."
      );
      browser.test.sendMessage("addons", addons);
    }''' % UBO),
            use_addon_manager='temporary')

        extension1.startup()
        extension2.startup()

        addons = extension2.await_message('addons')
        for id, extension in ((ID1, extension1), (ID2, extension2)):
            addon = next(a for a in addons if a['id'] == extension.id)
            self.assertEqual(addon['name'], id, f'The extension with id {id} was returned by getAll.')
            self.assertEqual(addon['shortName'], id, 'Additional extension metadata was correct')

        for id in (ID1, ID2):
            extension2.send_message('getAddon', id)
            addon = extension2.await_message('addon')
            self.assertEqual(addon['name'], id, f'The extension with id {id} was returned by get.')
            self.assertEqual(addon['shortName'], id, 'Additional extension metadata was correct')

        extension2.unload()
        extension1.unload()

    def test_03_management_event_page(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['management'],
                'background': {'persistent': False},
            },
            background=JS('''function background() {
        browser.management.onInstalled.addListener(details => {
          browser.test.sendMessage("onInstalled", details);
        });
        browser.management.onUninstalled.addListener(details => {
          browser.test.sendMessage("onUninstalled", details);
        });
        browser.management.onEnabled.addListener(() => {
          browser.test.sendMessage("onEnabled");
        });
        browser.management.onDisabled.addListener(() => {
          browser.test.sendMessage("onDisabled");
        });
      }'''))
        extension.startup()
        extension.terminate_background()

        test_ext = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'test-ext@mochitest'}},
            },
            background=JS('function () {}'))
        test_ext.startup()

        details = extension.await_message('onInstalled')
        self.assertEqual(test_ext.id, details['id'], 'got onInstalled event')

        # Test uninstalling an addon wakes up the watching extension.
        extension.terminate_background()
        test_ext.unload()
        details = extension.await_message('onUninstalled')
        self.assertEqual(test_ext.id, details['id'], 'got onUninstalled event')

        extension.unload()
