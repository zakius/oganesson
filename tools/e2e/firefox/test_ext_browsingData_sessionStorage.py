"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_browsingData_sessionStorage.html.

It runs as test_ext_browsingData_localStorage.py does: the three pages are one
local HTTPS server, the add-on that opens them is the same, and the add-on
under test has `true` where Firefox's asks SpecialPowers whether localStorage
is Gecko's newer implementation (LSNG). Firefox's setup task turns on the pref
privacy.userContext.enabled; this browser's containers are always on, so the
port has no setup."""

import tempfile
from pathlib import Path

from extension_test_utils import JS, FirefoxTest
from firefox.test_ext_browsingData_localStorage import HOSTS, OPEN_TABS_BACKGROUND, ROUTES
from harness import Server
from test_browser_traffic import certificate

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

    await sendMessageToTabs(tabs, "resetSessionStorage");

    await browser.browsingData.removeLocalStorage({
      hostnames: ["example.com"],
    });
    await browser.tabs.sendMessage(tabs["https://example.com/"].id, "checkSessionStorageCleared");
    await browser.tabs.sendMessage(tabs["https://example.net/"].id, "checkSessionStorageSet");
    await browser.tabs.sendMessage(tabs["https://test1.example.com/"].id, "checkSessionStorageSet");


    await sendMessageToTabs(tabs, "resetSessionStorage");
    await sendMessageToTabs(tabs, "checkSessionStorageSet");
    await browser.browsingData.removeLocalStorage({});
    await sendMessageToTabs(tabs, "checkSessionStorageCleared");

    await sendMessageToTabs(tabs, "resetSessionStorage");
    await sendMessageToTabs(tabs, "checkSessionStorageSet");
    await browser.browsingData.remove({}, { localStorage: true });
    await sendMessageToTabs(tabs, "checkSessionStorageCleared");


        // Can only delete cookieStoreId with LSNG enabled.
    if (true) {
      await sendMessageToTabs(tabs, "resetSessionStorage");
      await sendMessageToTabs(tabs, "checkSessionStorageSet");
      // Now passing only the cookieStoreId should clear all sessionStorage for that container
      await browser.browsingData.removeLocalStorage({
        cookieStoreId: "firefox-container-1",
      });
      await browser.tabs.sendMessage(tabs["https://example.com/"].id, "checkSessionStorageSet");
      await browser.tabs.sendMessage(tabs["https://example.net/"].id, "checkSessionStorageSet");

      // TODO: containers support is lacking on GeckoView (Bug 1643740)
      if (!navigator.userAgent.includes("Android")) {
        await browser.tabs.sendMessage(tabs["https://test1.example.com/"].id, "checkSessionStorageCleared");
      }

      await sendMessageToTabs(tabs, "resetSessionStorage");
      await sendMessageToTabs(tabs, "checkSessionStorageSet");

      // Happy path: Passing both hostname and cookieStoreId would clear the sessionStorage.
      await browser.browsingData.removeLocalStorage({
        cookieStoreId: "firefox-container-1",
        hostnames: ["test1.example.com"],
      });

      await browser.tabs.sendMessage(tabs["https://example.com/"].id, "checkSessionStorageSet");
      await browser.tabs.sendMessage(tabs["https://example.net/"].id, "checkSessionStorageSet");

      // TODO: containers support is lacking on GeckoView (Bug 1643740)
      if (!navigator.userAgent.includes("Android")) {
        await browser.tabs.sendMessage(tabs["https://test1.example.com/"].id, "checkSessionStorageCleared");
      }
      await sendMessageToTabs(tabs, "resetSessionStorage");
      await sendMessageToTabs(tabs, "checkSessionStorageSet");
      // Hostname doesn't match, so nothing cleared.
      await browser.browsingData.removeLocalStorage({
        cookieStoreId: "firefox-container-1",
        hostnames: ["example.net"],
      });
      await sendMessageToTabs(tabs, "checkSessionStorageSet");

      await sendMessageToTabs(tabs, "resetSessionStorage");
      await sendMessageToTabs(tabs, "checkSessionStorageSet");
      // Deleting private browsing mode data is silently ignored.
      await browser.browsingData.removeLocalStorage({
        cookieStoreId: "firefox-private",
      });
      await sendMessageToTabs(tabs, "checkSessionStorageSet");
    } else {
      await browser.test.assertRejects(
        browser.browsingData.removeLocalStorage({
          cookieStoreId: "firefox-container-1",
        }),
        "Firefox does not support clearing localStorage with 'cookieStoreId'.",
        "removeLocalStorage with cookieStoreId requires LSNG"
      );
    }

    await browser.browsingData.removeLocalStorage({});

    browser.test.notifyPass("done");
  }''')

CONTENT_SCRIPT = JS(r'''function contentScript() {
    browser.runtime.onMessage.addListener(async msg => {
      if (msg === "resetSessionStorage") {
        sessionStorage.clear();
        sessionStorage.setItem("key", "value");
      } else if (msg === "checkSessionStorageSet") {
        browser.test.assertEq(
          "value",
          sessionStorage.getItem("key"),
          `checkSessionStorageSet: ${location.href}`
        );
      } else if (msg === "checkSessionStorageCleared") {
        browser.test.assertEq(
          null,
          sessionStorage.getItem("key"),
          `checkSessionStorageCleared: ${location.href}`
        );
      }
    });
    browser.runtime.sendMessage("content-script-ready");
  }''')


class BrowsingDataSessionStorageTest(FirefoxTest):

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-browsingdata-ss-'))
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
