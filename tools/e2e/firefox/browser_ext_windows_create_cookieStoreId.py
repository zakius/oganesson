"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_windows_create_cookieStoreId.js.

The add-ons' code is Firefox's, as it is, but for the container's ID and
the new tab page: Firefox's first container, firefox-container-1, is
Personal here, firefox-container-personal, and the page a new window opens
without a URL, Firefox's about:home, is this browser's new tab page,
which webNavigation reports as chrome://new-tab-page/.

Firefox's permanent private browsing (the pref
browser.privatebrowsing.autostart) is the policy that forces private windows
here: the pref incognito.mode_availability, at 2, in a browser of its own
(WindowsCreateCookieStoreIdPermaPrivateTest). The pref
privacy.userContext.enabled, which turns Firefox's containers on, has no
equal: this browser's containers are always on. So userContext_disabled,
which turns them off, is left out."""

import json

from extension_test_utils import JS, FirefoxTest

# policy::IncognitoModeAvailability::kForced.
FORCED = 2

VALID_TEST_CASES = [
    {
        'description': 'no explicit URL',
        'createParams': {
            'cookieStoreId': 'firefox-container-personal',
        },
        'expectedCookieStoreIds': ['firefox-container-personal'],
        'expectedExecuteScriptResult': [
            # Default URL is the new tab page, and extensions cannot run
            # scripts in it.
            'Missing host permission for the tab',
        ],
    },
    {
        'description': 'one URL',
        'createParams': {
            'url': 'about:blank',
            'cookieStoreId': 'firefox-container-personal',
        },
        'expectedCookieStoreIds': ['firefox-container-personal'],
        'expectedExecuteScriptResult': ['about:blank - null'],
    },
    {
        'description': 'one URL in an array',
        'createParams': {
            'url': ['about:blank'],
            'cookieStoreId': 'firefox-container-personal',
        },
        'expectedCookieStoreIds': ['firefox-container-personal'],
        'expectedExecuteScriptResult': ['about:blank - null'],
    },
    {
        'description': 'two URLs in an array',
        'createParams': {
            'url': ['about:blank', 'about:blank'],
            'cookieStoreId': 'firefox-container-personal',
        },
        'expectedCookieStoreIds': ['firefox-container-personal', 'firefox-container-personal'],
        'expectedExecuteScriptResult': ['about:blank - null', 'about:blank - null'],
    },
]

VALID_BACKGROUND = r'''async function background(testCases) {
    let readyTabs = new Map();
    let tabReadyCheckers = new Set();
    browser.webNavigation.onCompleted.addListener(({ url, tabId, frameId }) => {
      if (frameId === 0) {
        readyTabs.set(tabId, url);
        browser.test.log(`Detected navigation in tab ${tabId} to ${url}.`);

        for (let check of tabReadyCheckers) {
          check(tabId, url);
        }
      }
    });
    async function awaitTabReady(tabId, expectedUrl) {
      if (readyTabs.get(tabId) === expectedUrl) {
        browser.test.log(`Tab ${tabId} was ready with URL ${expectedUrl}.`);
        return;
      }
      await new Promise(resolve => {
        browser.test.log(
          `Waiting for tab ${tabId} to load URL ${expectedUrl}...`
        );
        tabReadyCheckers.add(function check(completedTabId, completedUrl) {
          if (completedTabId === tabId && completedUrl === expectedUrl) {
            tabReadyCheckers.delete(check);
            resolve();
          }
        });
      });
      browser.test.log(`Tab ${tabId} is ready with URL ${expectedUrl}.`);
    }

    async function executeScriptAndGetResult(tabId) {
      try {
        return (
          await browser.tabs.executeScript(tabId, {
            matchAboutBlank: true,
            code: "`${document.URL} - ${origin}`",
          })
        )[0];
      } catch (e) {
        return e.message;
      }
    }
    for (let {
      description,
      createParams,
      expectedCookieStoreIds,
      expectedExecuteScriptResult,
    } of testCases) {
      let win = await browser.windows.create(createParams);

      browser.test.assertEq(
        expectedCookieStoreIds.length,
        win.tabs.length,
        "Expected number of tabs"
      );

      for (let [i, expectedCookieStoreId] of Object.entries(
        expectedCookieStoreIds
      )) {
        browser.test.assertEq(
          expectedCookieStoreId,
          win.tabs[i].cookieStoreId,
          `expected cookieStoreId for tab ${i} (${description})`
        );
      }

      for (let [i, expectedResult] of Object.entries(
        expectedExecuteScriptResult
      )) {
        // Wait until the the tab can process the tabs.executeScript calls.
        // TODO: Remove this when bug 1418655 and bug 1397667 are fixed.
        let expectedUrl = Array.isArray(createParams.url)
          ? createParams.url[i]
          : createParams.url || "chrome://new-tab-page/";
        await awaitTabReady(win.tabs[i].id, expectedUrl);

        let result = await executeScriptAndGetResult(win.tabs[i].id);
        browser.test.assertEq(
          expectedResult,
          result,
          `expected executeScript result for tab ${i} (${description})`
        );
      }

      await browser.windows.remove(win.id);
    }
    browser.test.sendMessage("done");
  }'''


class WindowsCreateCookieStoreIdTest(FirefoxTest):

    def run_extension(self, background, manifest=None, incognito_override=None):
        extension = self.load_extension(
            incognito_override=incognito_override, manifest=manifest,
            background=background)
        extension.startup()
        extension.await_message('done')
        extension.unload()

    def test_01_no_cookies_permission(self):
        self.run_extension(JS(r'''async function background() {
      await browser.test.assertRejects(
        browser.windows.create({ cookieStoreId: "firefox-container-personal" }),
        /No permission for cookieStoreId/,
        "cookieStoreId requires cookies permission"
      );
      browser.test.sendMessage("done");
    }'''))

    def test_02_invalid_cookieStoreId(self):
        self.run_extension(JS(r'''async function background() {
      await browser.test.assertRejects(
        browser.windows.create({ cookieStoreId: "not-firefox-container-1" }),
        /Illegal cookieStoreId/,
        "cookieStoreId must be valid"
      );

      await browser.test.assertRejects(
        browser.windows.create({ cookieStoreId: "firefox-private" }),
        /Illegal to set private cookieStoreId in a non-private window/,
        "cookieStoreId cannot be private in a non-private window"
      );
      await browser.test.assertRejects(
        browser.windows.create({
          cookieStoreId: "firefox-default",
          incognito: true,
        }),
        /Illegal to set non-private cookieStoreId in a private window/,
        "cookieStoreId cannot be non-private in an private window"
      );

      await browser.test.assertRejects(
        browser.windows.create({
          cookieStoreId: "firefox-container-personal",
          incognito: true,
        }),
        /Illegal to set non-private cookieStoreId in a private window/,
        "cookieStoreId cannot be a container tab ID in a private window"
      );

      browser.test.sendMessage("done");
    }'''), manifest={'permissions': ['cookies']}, incognito_override='spanning')

    def test_04_valid_cookieStoreId(self):
        self.run_extension(
            JS(VALID_BACKGROUND, json.dumps(VALID_TEST_CASES)),
            manifest={
                'host_permissions': ['*://*/*'],  # allows script in top-level about:blank.
                'permissions': ['cookies', 'webNavigation'],
            })

    def test_05_cookieStoreId_and_tabId(self):
        self.run_extension(JS(r'''async function background() {
      for (let cookieStoreId of ["firefox-default", "firefox-container-personal"]) {
        let { id: normalTabId } = await browser.tabs.create({ cookieStoreId });

        await browser.test.assertRejects(
          browser.windows.create({
            cookieStoreId: "firefox-private",
            tabId: normalTabId,
          }),
          /`cookieStoreId` must match the tab's cookieStoreId/,
          "Cannot use cookieStoreId for pre-existing tabs with a different cookieStoreId"
        );

        let win = await browser.windows.create({
          cookieStoreId,
          tabId: normalTabId,
        });
        browser.test.assertEq(
          cookieStoreId,
          win.tabs[0].cookieStoreId,
          "Adopted tab"
        );
        await browser.windows.remove(win.id);
      }

      {
        let privateWindow = await browser.windows.create({ incognito: true });
        let privateTabId = privateWindow.tabs[0].id;

        await browser.test.assertRejects(
          browser.windows.create({
            cookieStoreId: "firefox-default",
            tabId: privateTabId,
          }),
          /`cookieStoreId` must match the tab's cookieStoreId/,
          "Cannot use cookieStoreId for pre-existing tab in a private window"
        );
        let win = await browser.windows.create({
          cookieStoreId: "firefox-private",
          tabId: privateTabId,
        });
        browser.test.assertEq(
          "firefox-private",
          win.tabs[0].cookieStoreId,
          "Adopted private tab"
        );
        await browser.windows.remove(win.id);

        await browser.test.assertRejects(
          browser.windows.remove(privateWindow.id),
          /Invalid window ID:/,
          "The original private window should have been closed when its only tab was adopted."
        );
      }

      browser.test.sendMessage("done");
    }'''), manifest={'permissions': ['cookies']}, incognito_override='spanning')


class WindowsCreateCookieStoreIdPermaPrivateTest(FirefoxTest):
    prefs = {'incognito': {'mode_availability': FORCED}}

    def test_03_perma_private_browsing_mode(self):
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={
                'permissions': ['tabs', 'cookies'],
            },
            background=JS(r'''async function background() {
      await browser.test.assertRejects(
        browser.windows.create({ cookieStoreId: "firefox-container-personal" }),
        /Contextual identities are unavailable in permanent private browsing mode/,
        "cookieStoreId cannot be a container tab ID in perma-private browsing mode"
      );

      browser.test.sendMessage("done");
    }'''))
        extension.startup()
        extension.await_message('done')
        extension.unload()
