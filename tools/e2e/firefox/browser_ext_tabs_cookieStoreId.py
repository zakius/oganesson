"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_cookieStoreId.js.

The add-ons' code is Firefox's, as it is, but for the containers' IDs:
Firefox's first three containers, firefox-container-1, -2 and -3, are
Personal, Work and Banking here, firefox-container-personal, -work and
-banking. firefox-container-42, a container Firefox doesn't have, is one
this browser doesn't have either.

add_setup()'s pref privacy.userContext.enabled, which turns Firefox's
containers on, has no equal: this browser's containers are always on. So
userContext_disabled, which turns them off, is left out."""

from extension_test_utils import JS, FirefoxTest

TEST_CASES = [
    # No private window
    {
        'privateTab': False,
        'cookieStoreId': None,
        'success': True,
        'expectedCookieStoreId': 'firefox-default',
    },
    {
        'privateTab': False,
        'cookieStoreId': 'firefox-default',
        'success': True,
        'expectedCookieStoreId': 'firefox-default',
    },
    {
        'privateTab': False,
        'cookieStoreId': 'firefox-container-personal',
        'success': True,
        'expectedCookieStoreId': 'firefox-container-personal',
    },
    {
        'privateTab': False,
        'cookieStoreId': 'firefox-container-work',
        'success': True,
        'expectedCookieStoreId': 'firefox-container-work',
    },
    {
        'privateTab': False,
        'cookieStoreId': 'firefox-container-42',
        'failure': 'exist',
    },
    {
        'privateTab': False,
        'cookieStoreId': 'firefox-private',
        'failure': 'defaultToPrivate',
    },
    {'privateTab': False, 'cookieStoreId': 'wow', 'failure': 'illegal'},

    # Private window
    {
        'privateTab': True,
        'cookieStoreId': None,
        'success': True,
        'expectedCookieStoreId': 'firefox-private',
    },
    {
        'privateTab': True,
        'cookieStoreId': 'firefox-private',
        'success': True,
        'expectedCookieStoreId': 'firefox-private',
    },
    {
        'privateTab': True,
        'cookieStoreId': 'firefox-default',
        'failure': 'privateToDefault',
    },
    {
        'privateTab': True,
        'cookieStoreId': 'firefox-container-personal',
        'failure': 'privateToDefault',
    },
    {'privateTab': True, 'cookieStoreId': 'wow', 'failure': 'illegal'},
]

BACKGROUND = JS(r'''function () {
      function testTab(data, tab) {
        browser.test.assertTrue(data.success, "we want a success");
        browser.test.assertTrue(!!tab, "we have a tab");
        browser.test.assertEq(
          data.expectedCookieStoreId,
          tab.cookieStoreId,
          "tab should have the correct cookieStoreId"
        );
      }

      async function runTest(data) {
        try {
          // Tab Creation
          let tab;
          try {
            tab = await browser.tabs.create({
              windowId: data.privateTab
                ? this.privateWindowId
                : this.defaultWindowId,
              cookieStoreId: data.cookieStoreId,
            });

            browser.test.assertTrue(!data.failure, "we want a success");
          } catch (error) {
            browser.test.assertTrue(!!data.failure, "we want a failure");

            if (data.failure == "illegal") {
              browser.test.assertEq(
                `Illegal cookieStoreId: ${data.cookieStoreId}`,
                error.message,
                "runtime.lastError should report the expected error message"
              );
            } else if (data.failure == "defaultToPrivate") {
              browser.test.assertEq(
                "Illegal to set private cookieStoreId in a non-private window",
                error.message,
                "runtime.lastError should report the expected error message"
              );
            } else if (data.failure == "privateToDefault") {
              browser.test.assertEq(
                "Illegal to set non-private cookieStoreId in a private window",
                error.message,
                "runtime.lastError should report the expected error message"
              );
            } else if (data.failure == "exist") {
              browser.test.assertEq(
                `No cookie store exists with ID ${data.cookieStoreId}`,
                error.message,
                "runtime.lastError should report the expected error message"
              );
            } else {
              browser.test.fail("The test is broken");
            }

            browser.test.sendMessage("test-done");
            return;
          }

          // Tests for tab creation
          testTab(data, tab);

          {
            // Tests for tab querying
            let [tab] = await browser.tabs.query({
              windowId: data.privateTab
                ? this.privateWindowId
                : this.defaultWindowId,
              cookieStoreId: data.cookieStoreId,
            });

            browser.test.assertTrue(tab != undefined, "Tab found!");
            testTab(data, tab);
          }

          let stores = await browser.cookies.getAllCookieStores();

          let store = stores.find(store => store.id === tab.cookieStoreId);
          browser.test.assertTrue(!!store, "We have a store for this tab.");
          browser.test.assertTrue(
            store.tabIds.includes(tab.id),
            "tabIds includes this tab."
          );

          await browser.tabs.remove(tab.id);

          browser.test.sendMessage("test-done");
        } catch (e) {
          browser.test.fail("An exception has been thrown");
        }
      }

      async function initialize() {
        let win = await browser.windows.create({ incognito: true });
        this.privateWindowId = win.id;

        win = await browser.windows.create({ incognito: false });
        this.defaultWindowId = win.id;

        browser.test.sendMessage("ready");
      }

      async function shutdown() {
        await browser.windows.remove(this.privateWindowId);
        await browser.windows.remove(this.defaultWindowId);
        browser.test.sendMessage("gone");
      }

      // Waiting for messages
      browser.test.onMessage.addListener((msg, data) => {
        if (msg == "be-ready") {
          initialize();
        } else if (msg == "test") {
          runTest(data);
        } else {
          browser.test.assertTrue("finish", msg, "Shutting down");
          shutdown();
        }
      });
    }''')


class TabsCookieStoreIdTest(FirefoxTest):

    def test_01_tabs_create_cookieStoreId(self):
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={
                'permissions': ['tabs', 'cookies'],
            },
            background=BACKGROUND)

        extension.startup()

        # Tests must be ready...
        extension.send_message('be-ready')
        extension.await_message('ready')

        for test in TEST_CASES:
            extension.send_message('test', test)
            extension.await_message('test-done')

        # Waiting for shutting down...
        extension.send_message('finish')
        extension.await_message('gone')

        extension.unload()

    def test_02_tabs_query_cookiestoreid_nocookiepermission(self):
        extension = self.load_extension(
            background=JS(r'''async function background() {
      let tab = await browser.tabs.create({});
      browser.test.assertEq(
        "firefox-default",
        tab.cookieStoreId,
        "Expecting cookieStoreId for new tab"
      );
      let query = await browser.tabs.query({
        index: tab.index,
        cookieStoreId: tab.cookieStoreId,
      });
      browser.test.assertEq(
        "firefox-default",
        query[0].cookieStoreId,
        "Expecting cookieStoreId for new tab through browser.tabs.query"
      );
      await browser.tabs.remove(tab.id);
      browser.test.sendMessage("done");
    }'''))
        extension.startup()
        extension.await_message('done')
        extension.unload()

    def test_03_tabs_query_multiple_cookiestoreId(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['cookies'],
            },
            background=JS(r'''async function background() {
      let tab1 = await browser.tabs.create({
        cookieStoreId: "firefox-container-personal",
      });
      browser.test.log(`Tab created for cookieStoreId:${tab1.cookieStoreId}`);

      let tab2 = await browser.tabs.create({
        cookieStoreId: "firefox-container-work",
      });
      browser.test.log(`Tab created for cookieStoreId:${tab2.cookieStoreId}`);

      let tab3 = await browser.tabs.create({
        cookieStoreId: "firefox-container-banking",
      });
      browser.test.log(`Tab created for cookieStoreId:${tab3.cookieStoreId}`);

      let tabs = await browser.tabs.query({
        cookieStoreId: ["firefox-container-personal", "firefox-container-work"],
      });

      browser.test.assertEq(
        2,
        tabs.length,
        "Expecting tabs for firefox-container-personal and firefox-container-work"
      );

      browser.test.assertEq(
        "firefox-container-personal",
        tabs[0].cookieStoreId,
        "Expecting tab for firefox-container-personal cookieStoreId"
      );

      browser.test.assertEq(
        "firefox-container-work",
        tabs[1].cookieStoreId,
        "Expecting tab forfirefox-container-work cookieStoreId"
      );

      await browser.tabs.remove([tab1.id, tab2.id, tab3.id]);
      browser.test.sendMessage("test-done");
    }'''))
        extension.startup()
        extension.await_message('test-done')
        extension.unload()
