"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_unlimitedStorage.js and
toolkit/components/extensions/test/mochitest/test_ext_unlimitedStorage.html.

The add-on's code is Firefox's, as it is. An update is the add-on loaded again
with the same ID (extension_test_utils.Extension.startup()).

Left out: Firefox's site permissions "WebExtensions-unlimitedStorage" and
"persistent-storage", Gecko internals. That is all that
test_unlimitedStorage_restored_on_app_startup and
test_unlimitedStorage_origin_attributes check. The mochitest runs its add-on
twice, for storage.local before and after its move to IndexedDB, which Chromium
doesn't have, so it runs once here, and navigator.storage.persisted() stands for
Firefox's own question whether the storage is persistent.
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

    def test_02_background_storage_persist(self):
        extension = self.load_extension(
            background=JS('''async function background() {
      const PROMISE_RACE_TIMEOUT = 8000;

      await browser.storage.local.set({testkey: "testvalue"});
      await browser.test.sendMessage("storage-local-called");

      const requestStoragePersist = async () => {
        const persistAllowed = await navigator.storage.persist();
        if (!persistAllowed) {
          throw new Error("navigator.storage.persist() has been denied");
        }
      };

      await Promise.race([
        requestStoragePersist(),
        new Promise((resolve, reject) => {
          setTimeout(() => {
            reject(new Error("Timeout opening persistent db from background page"));
          }, PROMISE_RACE_TIMEOUT);
        }),
      ]).then(
        async () => {
          browser.test.assertTrue(
            await navigator.storage.persisted(),
            "Got the expected persist status for the storagePrincipal"
          );
          browser.test.notifyPass("indexeddb-storagePersistent-unlimitedStorage-done");
        },
        (error) => {
          browser.test.fail(`error while testing persistent IndexedDB storage: ${error}`);
          browser.test.notifyFail("indexeddb-storagePersistent-unlimitedStorage-done");
        }
      );
    }'''),
            manifest={
                'permissions': ['storage', 'unlimitedStorage'],
                'browser_specific_settings': {'gecko': {'id': 'test-storagePersist@mozilla'}},
            })
        extension.startup()
        extension.await_message('storage-local-called')
        extension.await_finish('indexeddb-storagePersistent-unlimitedStorage-done')
        extension.unload()
