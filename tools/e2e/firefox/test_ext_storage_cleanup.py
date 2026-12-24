"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_storage_cleanup.html.

The add-ons' code is Firefox's, as it is. Firefox's prefs keepStorageOnUninstall
and keepUuidOnUninstall keep the data over the first of two uninstalls. Here
the add-on that reads the data first is an update of the one that wrote it,
which keeps the data too. Firefox runs the storage.local task on each of its
two backends, which a pref picks: here it runs once."""

from extension_test_utils import JS, FirefoxTest

STORAGE_LOCAL_WRITE = JS(r'''async function writeData() {
  await browser.storage.local.set({hello: "world"});
  browser.test.sendMessage("finished");
}''')

STORAGE_LOCAL_READ = JS(r'''async function readData() {
  const matchBrowserStorage = await browser.storage.local.get("hello").then(result => {
    return (Object.keys(result).length == 1 && result.hello == "world");
  });

  browser.test.sendMessage("results", {matchBrowserStorage});
}''')

STORAGE_SYNC_WRITE = JS(r'''async function writeData() {
  await browser.storage.sync.set({hello: "world"});
  browser.test.sendMessage("finished");
}''')

STORAGE_SYNC_READ = JS(r'''async function readData() {
  const matchBrowserStorage = await browser.storage.sync.get("hello").then(result => {
    return (Object.keys(result).length == 1 && result.hello == "world");
  });

  browser.test.sendMessage("results", {matchBrowserStorage});
}''')

WEB_APIS_WRITE = JS(r'''async function writeData() {
  localStorage.setItem("hello", "world");

  let idbPromise = new Promise((resolve, reject) => {
    let req = indexedDB.open("test");
    req.onerror = e => {
      reject(new Error(`indexedDB open failed with ${e.errorCode}`));
    };

    req.onupgradeneeded = e => {
      let db = e.target.result;
      db.createObjectStore("store", {keyPath: "name"});
    };

    req.onsuccess = e => {
      let db = e.target.result;
      let transaction = db.transaction("store", "readwrite");
      let addreq = transaction.objectStore("store")
                              .add({name: "hello", value: "world"});
      addreq.onerror = addreqError => {
        reject(new Error(`add to indexedDB failed with ${addreqError.errorCode}`));
      };
      addreq.onsuccess = () => {
        resolve();
      };
    };
  });

  await idbPromise.then(() => {
    browser.test.sendMessage("finished");
  });
}''')

WEB_APIS_READ = JS(r'''async function readData() {
  let matchLocalStorage = (localStorage.getItem("hello") == "world");

  let idbPromise = new Promise((resolve, reject) => {
    let req = indexedDB.open("test");
    req.onerror = e => {
      reject(new Error(`indexedDB open failed with ${e.errorCode}`));
    };

    req.onupgradeneeded = () => {
      // no database, data is not present
      resolve(false);
    };

    req.onsuccess = e => {
      let db = e.target.result;
      let transaction = db.transaction("store", "readwrite");
      let addreq = transaction.objectStore("store").get("hello");
      addreq.onerror = addreqError => {
        reject(new Error(`read from indexedDB failed with ${addreqError.errorCode}`));
      };
      addreq.onsuccess = () => {
        let match = (addreq.result.value == "world");
        resolve(match);
      };
    };
  });

  await idbPromise.then(matchIDB => {
    let result = {matchLocalStorage, matchIDB};
    browser.test.sendMessage("results", result);
  });
}''')


class StorageCleanupTest(FirefoxTest):
    def check_uninstall(self, extension_id, write_data, read_data, *results):
        def start(background):
            extension = self.load_extension(
                manifest={
                    'browser_specific_settings': {'gecko': {'id': extension_id}},
                    'permissions': ['storage'],
                },
                background=background)
            extension.startup()
            return extension

        writer = start(write_data)
        writer.await_message('finished')

        reader = start(read_data)
        self.assertEqual(reader.await_message('results'), dict.fromkeys(results, True),
                         'data is still present')
        reader.unload()

        # Read again. This time, our data should be gone.
        reader = start(read_data)
        self.assertEqual(reader.await_message('results'), dict.fromkeys(results, False),
                         'data was cleared')
        reader.unload()

    def test_01_uninstall_with_webapi_storages(self):
        self.check_uninstall('storage.cleanup-WebAPIStorages@tests.mozilla.org',
                             WEB_APIS_WRITE, WEB_APIS_READ, 'matchLocalStorage', 'matchIDB')

    def test_02_uninstall_with_storage_local(self):
        self.check_uninstall('storage.cleanup-IDBBackend@tests.mozilla.org',
                             STORAGE_LOCAL_WRITE, STORAGE_LOCAL_READ, 'matchBrowserStorage')

    def test_03_uninstall_with_storage_sync(self):
        self.check_uninstall('storage.cleanup-sync@tests.mozilla.org',
                             STORAGE_SYNC_WRITE, STORAGE_SYNC_READ, 'matchBrowserStorage')
