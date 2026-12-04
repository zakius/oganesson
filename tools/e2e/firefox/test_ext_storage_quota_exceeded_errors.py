"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_storage_quota_exceeded_errors.js.

Firefox's test lowers Gecko's QuotaManager limit to 100 kB
(dom.quotaManager.temporaryStorage.fixedLimit) and stores about 1 MB in
storage.local. This browser has no such pref; its storage.local quota is
Chromium's QUOTA_BYTES, 10 MiB, so the add-on stores 11 MiB instead, which
goes over it as Firefox's 1 MB goes over 100 kB. The check is Firefox's: the
rejection names QuotaExceededError.

Firefox runs the add-on twice, as its storage moves to the IndexedDB backend
and once it is there, and checks ExtensionStorageIDB.isMigratedExtension()
after each. This browser has one backend: the add-on runs twice as there,
without the migration checks."""

from extension_test_utils import JS, FirefoxTest

EXT_ID = 'test-quota-exceeded@mochi.test'

# Firefox's background, with 11 MiB for its 1000 * 1024 characters.
BACKGROUND = r'''async function background() {
  const data = new Array(11 * 1024 * 1024).fill("x").join("");
  await browser.test.assertRejects(
    browser.storage.local.set({ data }),
    /QuotaExceededError/,
    "Got a rejection with the expected error message"
  );
  browser.test.sendMessage("data-stored");
}'''


class StorageQuotaExceededErrorsTest(FirefoxTest):

    def load(self):
        return self.load_extension(
            manifest={
                'permissions': ['storage'],
                'browser_specific_settings': {'gecko': {'id': EXT_ID}},
            },
            background=JS(BACKGROUND))

    def test_01_storage_local_set_quota_exceeded_error(self):
        # Run test on a test extension being migrated to the IDB backend.
        extension = self.load()
        extension.startup()
        extension.await_message('data-stored', timeout=60)
        extension.unload()

        # Run again on a test extension already migrated to the IDB backend.
        extension_updated = self.load()
        extension_updated.startup()
        extension_updated.await_message('data-stored', timeout=60)
        extension_updated.unload()
