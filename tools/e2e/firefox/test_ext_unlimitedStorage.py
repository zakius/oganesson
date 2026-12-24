"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_unlimitedStorage.js.

The add-on's code is Firefox's, as it is. An update is the add-on loaded again
with the same ID (extension_test_utils.Extension.startup()).

Left out: Firefox's site permissions "WebExtensions-unlimitedStorage" and
"persistent-storage", Gecko internals. That is all that
test_unlimitedStorage_restored_on_app_startup and
test_unlimitedStorage_origin_attributes check.
"""

from extension_test_utils import JS, FirefoxTest


class UnlimitedStorageTest(FirefoxTest):

    def test_01_unlimited_storage_removed_on_update(self):
        background = '''function background() {
    browser.test.onMessage.addListener(async msg => {
      switch (msg) {
        case "set-storage":
          browser.test.log(`storing data in storage.local`);
          await browser.storage.local.set({ akey: "somevalue" });
          browser.test.log(`data stored in storage.local successfully`);
          break;
        case "has-storage": {
          browser.test.log(`checking data stored in storage.local`);
          const data = await browser.storage.local.get(["akey"]);
          browser.test.assertEq(
            data.akey,
            "somevalue",
            "Got storage.local data"
          );
          break;
        }
        default:
          browser.test.fail(`Unexpected test message: ${msg}`);
      }

      browser.test.sendMessage(`${msg}:done`);
    });
  }'''

        def version(number, permissions):
            return self.load_extension(
                background=JS(background),
                manifest={
                    'permissions': permissions,
                    'browser_specific_settings': {
                        'gecko': {'id': 'test-unlimitedStorage-removed-on-update@mozilla'}},
                    'version': number,
                })

        extension = version('1', ['unlimitedStorage', 'storage'])
        extension.startup()

        extension.send_message('set-storage')
        extension.await_message('set-storage:done')
        extension.send_message('has-storage')
        extension.await_message('has-storage:done')

        # Simulate an update which do not require the unlimitedStorage permission.
        updated = version('2', ['storage'])
        updated.startup()
        self.is_(updated.id, extension.id, 'upgraded extension has the expected principal')

        # Verify that the previously stored data has not been
        # removed as a side effect of removing the unlimitedStorage
        # permission.
        updated.send_message('has-storage')
        updated.await_message('has-storage:done')

        updated.unload()
        extension.unload(check=False)
