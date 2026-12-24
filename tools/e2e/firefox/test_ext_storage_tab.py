"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_storage_tab.js.

The add-ons' code is Firefox's, as it is. Firefox runs each task on each of
its two storage.local backends, which a pref picks. This browser has one, so
each task runs once.

The page that leaves for about:blank during its call has no load that the port
could wait for: it waits until the page's item is in the storage."""

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

TAB_HTML = """<!DOCTYPE html>
<html>
  <head>
    <meta charset="utf-8">
    <script src="tab.js"></script>
  </head>
</html>"""

MULTIPLE_PAGES_BACKGROUND = JS(r'''async function background() {
  function awaitMessage(expectedMsg, api = "test") {
    return new Promise(resolve => {
      browser[api].onMessage.addListener(function listener(msg) {
        if (msg === expectedMsg) {
          browser[api].onMessage.removeListener(listener);
          resolve();
        }
      });
    });
  }

  let tabReady = awaitMessage("tab-ready", "runtime");

  try {
    let storage = browser.storage.local;

    browser.test.sendMessage(
      "load-page",
      browser.runtime.getURL("tab.html")
    );
    await awaitMessage("page-loaded");
    await tabReady;

    let result = await storage.get("key");
    browser.test.assertEq(undefined, result.key, "Key should be undefined");

    await browser.runtime.sendMessage("tab-set-key");

    result = await storage.get("key");
    browser.test.assertEq(
      JSON.stringify({ foo: { bar: "baz" } }),
      JSON.stringify(result.key),
      "Key should be set to the value from the tab"
    );

    browser.test.sendMessage("remove-page");
    await awaitMessage("page-removed");

    result = await storage.get("key");
    browser.test.assertEq(
      JSON.stringify({ foo: { bar: "baz" } }),
      JSON.stringify(result.key),
      "Key should still be set to the value from the tab"
    );

    browser.test.notifyPass("storage-multiple");
  } catch (e) {
    browser.test.fail(`Error: ${e} :: ${e.stack}`);
    browser.test.notifyFail("storage-multiple");
  }
}''')

MULTIPLE_PAGES_TAB = JS(r'''function () {
  browser.test.log("tab");
  browser.runtime.onMessage.addListener(msg => {
    if (msg == "tab-set-key") {
      return browser.storage.local.set({ key: { foo: { bar: "baz" } } });
    }
  });

  browser.runtime.sendMessage("tab-ready");
}''')

DESTROYED_CONTEXT_BACKGROUND = JS(r'''async function background() {
  let numberOfChanges = 0;
  browser.storage.onChanged.addListener((changes, areaName) => {
    if (areaName !== "local") {
      browser.test.fail(
        `Received unexpected storage changes for "${areaName}"`
      );
    }

    numberOfChanges++;
  });

  browser.test.onMessage.addListener(async ({ msg, values }) => {
    switch (msg) {
      case "storage-set": {
        await browser.storage.local.set(values);
        browser.test.sendMessage("storage-set:done");
        break;
      }
      case "storage-get": {
        const res = await browser.storage.local.get();
        browser.test.sendMessage("storage-get:done", res);
        break;
      }
      case "storage-changes": {
        browser.test.sendMessage("storage-changes-count", numberOfChanges);
        break;
      }
      default:
        browser.test.fail(`Received unexpected message: ${msg}`);
    }
  });

  browser.test.sendMessage(
    "ext-page-url",
    browser.runtime.getURL("tab.html")
  );
}''')

DESTROYED_CONTEXT_TAB = JS(r'''function () {
  browser.test.log("Extension tab - calling storage.local API method");
  // Call the storage.local API from a tab that is going to be quickly closed.
  browser.storage.local.set({
    "test-key-from-destroying-context": "testvalue2",
  });
  // Navigate away from the extension page, so that the storage.local API call will be unable
  // to send the call to the caller context (because it has been destroyed in the meantime).
  window.location = "about:blank";
}''')


class StorageTabTest(FirefoxTest):
    def test_01_storage_local_from_tab(self):
        extension = self.load_extension(
            manifest={'permissions': ['storage']},
            background=MULTIPLE_PAGES_BACKGROUND,
            files={'tab.html': TAB_HTML, 'tab.js': MULTIPLE_PAGES_TAB})
        extension.startup()
        page = self.open_tab(extension.await_message('load-page'))
        extension.send_message('page-loaded')
        extension.await_message('remove-page')
        self.browser.close_target(page)
        extension.send_message('page-removed')
        extension.await_finish('storage-multiple')
        extension.unload()

    def test_02_storage_local_destroyed_context_promise(self):
        extension = self.load_extension(
            manifest={'permissions': ['storage']},
            background=DESTROYED_CONTEXT_BACKGROUND,
            files={'tab.html': TAB_HTML, 'tab.js': DESTROYED_CONTEXT_TAB})
        extension.startup()

        def stored():
            extension.send_message({'msg': 'storage-get'})
            return extension.await_message('storage-get:done')

        page = self.browser.new_tab(extension.await_message('ext-page-url'))
        wait_for(stored, what="the page's item in the storage")

        extension.send_message({
            'msg': 'storage-set',
            'values': {'test-key-from-background-page': 'test-value'},
        })
        extension.await_message('storage-set:done')

        self.assertEqual(stored(), {
            'test-key-from-background-page': 'test-value',
            'test-key-from-destroying-context': 'testvalue2',
        }, 'Got the expected data set in the storage.local backend')

        extension.send_message({'msg': 'storage-changes'})
        self.assertEqual(extension.await_message('storage-changes-count'), 2,
                         'Got the expected number of storage.onChanged event received')

        self.browser.close_target(page)
        extension.unload()
