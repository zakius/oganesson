"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_browsingData_localStorage.html.

https://example.com/, https://example.net/ and https://test1.example.com/
are one local HTTPS server here, with --ignore-certificate-errors for its own
certificate. The add-ons' code is Firefox's, but for two things this browser
has in another form:
- Firefox's container 1 is Personal, as this browser's first, whose
  cookieStoreId is firefox-container-personal.
- The add-on reads SpecialPowers.Services.domStorageManager.
  nextGenLocalStorageEnabled, a Gecko internal: whether localStorage is
  Firefox's newer, per-origin implementation (LSNG). Chromium's localStorage
  is per origin too, so the add-on has `true` there, and runs LSNG's checks.

Firefox's setup task turns on the pref privacy.userContext.enabled; this
browser's containers are always on, so the port has no setup.

test_02's chrome script stores IndexedDB data with SiteDataTestUtils for
about:newtab and for a file: page. The file: page's data is a file: page's
IndexedDB here, which the test's own step writes in a tab. about:newtab's is
left out: it is the storage of Firefox's own privileged page, a Gecko
internal, which no page here can write for this browser's new tab page.

test_03 skips itself in Firefox when the pref
dom.storage.enable_unsupported_legacy_implementation is on, Gecko's older
localStorage. Chromium has one localStorage, per origin, so the test always
runs."""

import tempfile
from pathlib import Path

from extension_test_utils import JS, FirefoxTest
from harness import Server
from test_browser_traffic import certificate

HOSTS = ('example.com', 'example.net', 'test1.example.com')
ROUTES = {'/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>page</title><p>page')}

BACKGROUND = JS(r'''async function background() {
    function waitForTabs() {
      return new Promise(resolve => {
        let tabs = {};

        let listener = async (msg, { tab }) => {
          if (msg !== "content-script-ready") {
            return;
          }

          tabs[tab.url] = tab;
          if (Object.keys(tabs).length == 3) {
            browser.runtime.onMessage.removeListener(listener);
            resolve(tabs);
          }
        };
        browser.runtime.onMessage.addListener(listener);
      });
    }

    function sendMessageToTabs(tabs, message) {
      return Promise.all(
        Object.values(tabs).map(tab => {
          return browser.tabs.sendMessage(tab.id, message);
        })
      );
    }

    let tabs = await waitForTabs();

    browser.test.assertRejects(
      browser.browsingData.removeLocalStorage({ since: Date.now() }),
      "Firefox does not support clearing localStorage with 'since'.",
      "Expected error received when using unimplemented parameter 'since'."
    );

    await sendMessageToTabs(tabs, "resetLocalStorage");
    await browser.browsingData.removeLocalStorage({
      hostnames: ["example.com"],
    });
    await browser.tabs.sendMessage(tabs["https://example.com/"].id, "checkLocalStorageCleared");
    await browser.tabs.sendMessage(tabs["https://example.net/"].id, "checkLocalStorageSet");

    if (
      true === false
    ) {
      // This assertion fails when localStorage is using the legacy
      // implementation (See Bug 1595431).
      browser.test.log("Skipped assertion on nextGenLocalStorageEnabled=false");
    } else {
      await browser.tabs.sendMessage(tabs["https://test1.example.com/"].id, "checkLocalStorageSet");
    }

    await sendMessageToTabs(tabs, "resetLocalStorage");
    await sendMessageToTabs(tabs, "checkLocalStorageSet");
    await browser.browsingData.removeLocalStorage({});
    await sendMessageToTabs(tabs, "checkLocalStorageCleared");

    await sendMessageToTabs(tabs, "resetLocalStorage");
    await sendMessageToTabs(tabs, "checkLocalStorageSet");
    await browser.browsingData.remove({}, { localStorage: true });
    await sendMessageToTabs(tabs, "checkLocalStorageCleared");

    // Can only delete cookieStoreId with LSNG enabled.
    if (true) {
      await sendMessageToTabs(tabs, "resetLocalStorage");
      await sendMessageToTabs(tabs, "checkLocalStorageSet");
      await browser.browsingData.removeLocalStorage({
        cookieStoreId: "firefox-container-personal",
      });
      await browser.tabs.sendMessage(tabs["https://example.com/"].id, "checkLocalStorageSet");
      await browser.tabs.sendMessage(tabs["https://example.net/"].id, "checkLocalStorageSet");

      // TODO: containers support is lacking on GeckoView (Bug 1643740)
      if (!navigator.userAgent.includes("Android")) {
        await browser.tabs.sendMessage(tabs["https://test1.example.com/"].id, "checkLocalStorageCleared");
      }

      await sendMessageToTabs(tabs, "resetLocalStorage");
      await sendMessageToTabs(tabs, "checkLocalStorageSet");
      // Hostname doesn't match, so nothing cleared.
      await browser.browsingData.removeLocalStorage({
        cookieStoreId: "firefox-container-personal",
        hostnames: ["example.net"],
      });
      await sendMessageToTabs(tabs, "checkLocalStorageSet");

      await sendMessageToTabs(tabs, "resetLocalStorage");
      await sendMessageToTabs(tabs, "checkLocalStorageSet");
      // Deleting private browsing mode data is silently ignored.
      await browser.browsingData.removeLocalStorage({
        cookieStoreId: "firefox-private",
      });
      await sendMessageToTabs(tabs, "checkLocalStorageSet");
    } else {
      await browser.test.assertRejects(
        browser.browsingData.removeLocalStorage({
          cookieStoreId: "firefox-container-personal",
        }),
        "Firefox does not support clearing localStorage with 'cookieStoreId'.",
        "removeLocalStorage with cookieStoreId requires LSNG"
      );
    }

    // Cleanup (checkLocalStorageCleared creates empty LS databases).
    await browser.browsingData.removeLocalStorage({});

    browser.test.notifyPass("done");
  }''')

CONTENT_SCRIPT = JS(r'''function contentScript() {
    browser.runtime.onMessage.addListener(msg => {
      if (msg === "resetLocalStorage") {
        localStorage.clear();
        localStorage.setItem("test", "test");
      } else if (msg === "checkLocalStorageSet") {
        browser.test.assertEq(
          "test",
          localStorage.getItem("test"),
          `checkLocalStorageSet: ${location.href}`
        );
      } else if (msg === "checkLocalStorageCleared") {
        browser.test.assertEq(
          null,
          localStorage.getItem("test"),
          `checkLocalStorageCleared: ${location.href}`
        );
      }
    });
    browser.runtime.sendMessage("content-script-ready");
  }''')

OPEN_TABS_BACKGROUND = JS(r'''async function background() {
      const TABS = [
        { url: "https://example.com" },
        { url: "https://example.net" },
        {
          url: "https://test1.example.com",
          cookieStoreId: 'firefox-container-personal',
        },
      ];

      function awaitLoad(tabId) {
        return new Promise(resolve => {
          browser.tabs.onUpdated.addListener(function listener(tabId_, changed) {
            if (tabId == tabId_ && changed.status == "complete") {
              browser.tabs.onUpdated.removeListener(listener);
              resolve();
            }
          });
        });
      }

      let tabs = [];
      let loaded = [];
      for (let options of TABS) {
        let tab = await browser.tabs.create(options);
        loaded.push(awaitLoad(tab.id));
        tabs.push(tab);
      }

      await Promise.all(loaded);

      browser.test.onMessage.addListener(async msg => {
        if (msg === "cleanup") {
          const tabIds = tabs.map(tab => tab.id);
          let removedTabs = 0;
          browser.tabs.onRemoved.addListener(tabId => {
            browser.test.log(`Removing tab ${tabId}.`);
            if (tabIds.includes(tabId)) {
              removedTabs++;
              if (removedTabs == tabIds.length) {
                browser.test.sendMessage("done");
              }
            }
          });
          await browser.tabs.remove(tabIds);
        }
      });
    }''')

# SiteDataTestUtils.addToIndexedDB(origin): a record in the object store
# TestStore of the database TestDatabase, here from a page of the origin.
ADD_TO_INDEXED_DB = r'''new Promise((resolve, reject) => {
  let request = indexedDB.open("TestDatabase", 1);
  request.onupgradeneeded = () => request.result.createObjectStore("TestStore");
  request.onerror = () => reject(request.error);
  request.onsuccess = () => {
    let transaction = request.result.transaction("TestStore", "readwrite");
    transaction.objectStore("TestStore").put("bar", "foo");
    transaction.oncomplete = () => resolve(true);
    transaction.onerror = () => reject(transaction.error);
  };
})'''


class BrowsingDataLocalStorageTest(FirefoxTest):

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-browsingdata-ls-'))
        cls.https = Server(ROUTES, tls=certificate(cls.folder, 'example.com'))
        cls.host_rules = tuple(f'MAP {host} 127.0.0.1:{cls.https.port}' for host in HOSTS)
        cls.browser_args = (*cls.browser_args, '--ignore-certificate-errors')
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.https.stop()

    def test_01_local_storage(self):
        # This extension is responsible for opening tabs with a specified
        # cookieStoreId, we use a separate extension to make sure that
        # browsingData works without the cookies permission.
        open_tabs_extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'name': 'Open tabs',
                'browser_specific_settings': {'gecko': {'id': 'open-tabs@tests.mozilla.org'}},
                'permissions': ['cookies'],
            },
            background=OPEN_TABS_BACKGROUND)

        extension = self.load_extension(
            use_addon_manager='permanent',
            background=BACKGROUND,
            manifest={
                'name': 'Test Extension',
                'browser_specific_settings': {'gecko': {'id': 'localStorage@tests.mozilla.org'}},
                'permissions': ['browsingData', 'tabs'],
                'content_scripts': [{
                    'matches': [
                        'https://example.com/',
                        'https://example.net/',
                        'https://test1.example.com/',
                    ],
                    'js': ['content-script.js'],
                    'run_at': 'document_end',
                }],
            },
            files={'content-script.js': CONTENT_SCRIPT})

        open_tabs_extension.startup()

        extension.startup()
        extension.await_finish('done')
        extension.unload()

        open_tabs_extension.send_message('cleanup')
        open_tabs_extension.await_message('done')
        open_tabs_extension.unload()

    def test_02_browserData_on_aboutnewtab_and_file_data(self):
        """Verify that browsingData.removeLocalStorage doesn't break on data
        stored in about:newtab or file principals."""
        extension = self.load_extension(
            use_addon_manager='permanent',
            background=JS(r'''async function background() {
      await browser.browsingData.removeLocalStorage({}).catch(err => {
        browser.test.fail(`${err} :: ${err.stack}`);
      });
      browser.test.sendMessage("done");
    }'''),
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'indexed-db-file@test.mozilla.org'}},
                'permissions': ['browsingData'],
            })

        file_page = self.folder / 'file.html'
        file_page.write_text('<!DOCTYPE html><title>file</title><p>file')
        page = self.open_tab(file_page.as_uri())
        page.eval(ADD_TO_INDEXED_DB, gesture=False)
        self.browser.close_target(page)

        extension.startup()
        extension.await_message('done')
        extension.unload()

    def test_03_browserData_should_not_remove_extension_data(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            background=JS(r'''async function background() {
      window.localStorage.setItem("key", "value");
      await browser.browsingData.removeLocalStorage({}).catch(err => {
        browser.test.fail(`${err} :: ${err.stack}`);
      });
      browser.test.sendMessage("done", window.localStorage.getItem("key"));
    }'''),
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'extension-data@tests.mozilla.org'}},
                'permissions': ['browsingData'],
            })

        extension.startup()
        ls_value = extension.await_message('done')
        self.is_(ls_value, 'value', 'Got the expected localStorage data')
        extension.unload()
