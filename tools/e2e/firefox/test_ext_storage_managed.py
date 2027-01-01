"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_storage_managed.js.

The data comes from a native manifest in the test's home directory
(head_storage_managed.py). Left out the console warnings from Gecko's
unimplemented storage.managed.onChanged event."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import data_routes
from firefox.head_storage_managed import write_manifest

ID = 'test-storage-managed@mozilla.com'
DATA = {'null': None, 'str': 'hello', 'obj': {'a': [2, 3], 'b': True}}


class StorageManagedTest(FirefoxTest):
    hosts = ('example.com',)
    routes = data_routes('file_sample.html')

    def managed_extension(self, background=None, files=None, **manifest):
        write_manifest(self, ID, DATA)
        extension = self.load_extension(manifest={
            'browser_specific_settings': {'gecko': {'id': ID}},
            'permissions': ['storage'],
            **manifest,
        }, files=files, background=background)
        extension.startup()
        return extension

    def test_storage_managed(self):
        extension = self.managed_extension(background=JS('''async function () {
      await browser.test.assertRejects(
        browser.storage.managed.set({ a: 1 }),
        /storage.managed is read-only/,
        "browser.storage.managed.set() rejects because it's read only"
      );

      await browser.test.assertRejects(
        browser.storage.managed.remove("str"),
        /storage.managed is read-only/,
        "browser.storage.managed.remove() rejects because it's read only"
      );

      await browser.test.assertRejects(
        browser.storage.managed.clear(),
        /storage.managed is read-only/,
        "browser.storage.managed.clear() rejects because it's read only"
      );

      browser.test.sendMessage(
        "results",
        await Promise.all([
          browser.storage.managed.get(),
          browser.storage.managed.get("str"),
          browser.storage.managed.get(["null", "obj"]),
          browser.storage.managed.get({ str: "a", num: 2 }),
        ])
      );

      browser.test.sendMessage(
        "getKeysResults",
        await browser.storage.managed.getKeys()
      );

      browser.test.sendMessage(
        "getBytesInUseAllResults",
        await browser.storage.managed.getBytesInUse()
      );

      browser.test.sendMessage(
        "getBytesInUseStrKeyResults",
        await browser.storage.managed.getBytesInUse("str")
      );

      browser.test.sendMessage(
        "getBytesInUseArrayKeyResults",
        await browser.storage.managed.getBytesInUse(["str", "obj"])
      );

      browser.test.sendMessage(
        "getBytesInUseInvalidKeyResults",
        await browser.storage.managed.getBytesInUse("foo")
      );
    }'''))
        self.is_(extension.await_message('results'), [
            DATA, {'str': 'hello'}, {'null': None, 'obj': DATA['obj']}, {'str': 'hello', 'num': 2},
        ], 'Values and defaults returned by managed.get')
        self.is_(extension.await_message('getKeysResults'), list(DATA), 'Managed keys')
        for keys in ('All', 'StrKey', 'ArrayKey', 'InvalidKey'):
            self.is_(extension.await_message(f'getBytesInUse{keys}Results'), 0, f'Bytes in use for {keys}')
        extension.unload()

    def test_storage_managed_from_content_script(self):
        extension = self.managed_extension(
            content_scripts=[{'js': ['contentscript.js'], 'matches': ['*://*/*'],
                              'run_at': 'document_end'}],
            files={'contentscript.js': JS('''async function () {
        browser.test.sendMessage(
          "results",
          await browser.storage.managed.get()
        );
      }''')})
        page = self.open_tab('http://example.com/data/file_sample.html')
        self.is_(extension.await_message('results'), DATA, 'Content script reads managed values')
        self.browser.close_target(page)
        extension.unload()

    def missing(self, background):
        extension = self.load_extension(manifest={'permissions': ['storage']}, background=JS(background))
        extension.startup()
        extension.await_finish()
        extension.unload()

    def test_manifest_not_found(self):
        self.missing('''async function () {
      await browser.test.assertRejects(
        browser.storage.managed.get({ a: 1 }),
        /Managed storage manifest not found/,
        "browser.storage.managed.get() rejects when without manifest"
      );

      browser.test.notifyPass();
    }''')

    def test_manifest_not_found_with_listeners(self):
        self.missing('''async function () {
      const dummyListener = () => {};
      browser.storage.managed.onChanged.addListener(dummyListener);
      browser.test.assertTrue(
        browser.storage.managed.onChanged.hasListener(dummyListener),
        "addListener works according to hasListener"
      );
      browser.storage.managed.onChanged.removeListener(dummyListener);

      // We should get a warning for each registration.
      browser.storage.managed.onChanged.addListener(() => {});
      browser.storage.managed.onChanged.addListener(() => {});
      browser.storage.managed.onChanged.addListener(() => {});

      // Invoke the storage.managed API to make sure that we have made a
      // round trip to the parent process and back. This is because event
      // registration is async but we cannot await (bug 1300234).
      await browser.test.assertRejects(
        browser.storage.managed.get({ a: 1 }),
        /Managed storage manifest not found/,
        "browser.storage.managed.get() rejects when without manifest"
      );

      browser.test.notifyPass();
    }''')
