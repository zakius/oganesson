"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_storage_sanitizer.js.

The add-ons' code is Firefox's, as it is. Firefox's Sanitizer clears its
"offlineApps", the sites' data. Here the port clears "Cookies and other site
data" of all time, through chrome://settings' own message."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''function () {
  browser.test.onMessage.addListener(async (msg, args) => {
    let result = {};
    switch (msg) {
      case "set-storage-data":
        await window.testWriteKey(...args);
        break;
      case "get-storage-data": {
        const value = await window.testReadKey(args[0]);
        browser.test.assertEq(args[1], value, "Got the expected value");
        break;
      }
      default:
        browser.test.fail(`Unexpected test message received: ${msg}`);
    }

    browser.test.sendMessage(`${msg}:done`, result);
  });
}''')

INDEXED_DB_HELPERS = JS(r'''function indexedDBStorageHelpers() {
  const getIDBStore = () =>
    new Promise(resolve => {
      let dbreq = window.indexedDB.open("TestDB");
      dbreq.onupgradeneeded = () =>
        dbreq.result.createObjectStore("TestStore");
      dbreq.onsuccess = () => resolve(dbreq.result);
    });

  // Export writeKey and readKey storage test helpers.
  window.testWriteKey = (k, v) =>
    getIDBStore().then(db => {
      const tx = db.transaction("TestStore", "readwrite");
      const store = tx.objectStore("TestStore");
      return new Promise((resolve, reject) => {
        tx.oncomplete = evt => resolve(evt.target.result);
        tx.onerror = evt => reject(evt.target.error);
        store.add(v, k);
      });
    });
  window.testReadKey = k =>
    getIDBStore().then(db => {
      const tx = db.transaction("TestStore");
      const store = tx.objectStore("TestStore");
      return new Promise((resolve, reject) => {
        const req = store.get(k);
        tx.oncomplete = () => resolve(req.result);
        tx.onerror = evt => reject(evt.target.error);
      });
    });
}''')

LOCAL_STORAGE_HELPERS = JS(r'''function indexedDBStorageHelpers() {
  // Export writeKey and readKey storage test helpers.
  window.testWriteKey = (k, v) => window.localStorage.setItem(k, v);
  window.testReadKey = k => window.localStorage.getItem(k);
}''')


class StorageSanitizerTest(FirefoxTest):
    def check_sanitize(self, storage_helpers):
        extension = self.load_extension(
            manifest={
                'permissions': ['storage'],
                'background': {'scripts': ['storageHelpers.js', 'background.js']},
            },
            files={'storageHelpers.js': storage_helpers, 'background.js': BACKGROUND})
        extension.startup()

        extension.send_message('set-storage-data', ['aKey', 'aValue'])
        extension.await_message('set-storage-data:done')

        extension.send_message('get-storage-data', ['aKey', 'aValue'])
        extension.await_message('get-storage-data:done')

        self.browser.clear_browsing_data('browser.clear_data.cookies')
        extension.send_message('get-storage-data', ['aKey', 'aValue'])
        extension.await_message('get-storage-data:done')

        extension.unload()

    def test_01_sanitize_extension_indexed_db(self):
        self.check_sanitize(INDEXED_DB_HELPERS)

    def test_02_sanitize_extension_local_storage(self):
        self.check_sanitize(LOCAL_STORAGE_HELPERS)
