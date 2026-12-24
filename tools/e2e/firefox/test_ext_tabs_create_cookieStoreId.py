"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_tabs_create_cookieStoreId.html.

The add-ons' code is Firefox's, as it is, but the add-on's page has
`chrome-extension:` where Firefox has `moz-extension:`. Firefox's first
container, firefox-container-1, is Personal here too. https://example.com/ is a local server
here.

Firefox's permanent private browsing (the pref
browser.privatebrowsing.autostart) is the policy that forces private windows
here: the pref incognito.mode_availability, at 2, in a browser of its own
(TabsCreateCookieStoreIdPermaPrivateTest). Firefox's test turns the pref on
under an open normal window; with the policy every window is private from the
start, so tabs.create() gives the error of a container in a private window,
which Firefox's code (getUserContextIdForCookieStoreId()) also checks first. The pref
privacy.userContext.enabled, which turns Firefox's containers on, has no
equal: this browser's containers are always on. So userContext_disabled,
which turns them off, is left out."""

import json
import tempfile
from pathlib import Path

from extension_test_utils import JS, FirefoxTest
from harness import Server
from test_browser_traffic import certificate

# policy::IncognitoModeAvailability::kForced.
FORCED = 2

HTML = {'Content-Type': 'text/html'}
ROUTES = {
    '/': (200, HTML, b'<!DOCTYPE html><title>example.com</title>'),
}

VALID_TEST_CASES = [
    {
        'description': 'no explicit URL',
        'createProperties': {
            'cookieStoreId': 'firefox-container-1',
        },
        'expectedCookieStoreId': 'firefox-container-1',
    },
    {
        'description': 'pass explicit url',
        'createProperties': {
            'url': 'about:blank',
            'cookieStoreId': 'firefox-container-1',
        },
        'expectedCookieStoreId': 'firefox-container-1',
    }, {
        'description': 'pass explicit not-blank url',
        'createProperties': {
            'url': 'https://example.com/',
            'cookieStoreId': 'firefox-container-1',
        },
        'expectedCookieStoreId': 'firefox-container-1',
    }, {
        'description': 'pass extension page url',
        'createProperties': {
            'url': 'blank.html',
            'cookieStoreId': 'firefox-container-1',
        },
        'expectedCookieStoreId': 'firefox-container-1',
    }
]

VALID_BACKGROUND = r'''async function background(testCases) {
    for (let { createProperties, expectedCookieStoreId } of testCases) {
      const { url } = createProperties;
      const updatedPromise = new Promise(resolve => {
        const onUpdated = (changedTabId, changed) => {
          // Loading an extension page causes two `about:blank` messages
          // because of the process switch
          if (changed.url && (url == "about:blank" || changed.url != "about:blank")) {
            browser.tabs.onUpdated.removeListener(onUpdated);
            resolve({tabId: changedTabId, url: changed.url});
          }
        };
        browser.tabs.onUpdated.addListener(onUpdated);
      });

      const tab = await browser.tabs.create(createProperties);
      browser.test.assertEq(
        expectedCookieStoreId,
        tab.cookieStoreId,
        "Expected cookieStoreId for container tab"
      );

      if (url && url !== "about:blank") {
        // Make sure tab can load successfully
        const updated = await updatedPromise;
        browser.test.assertEq(tab.id, updated.tabId, `Expected value for tab.id`);
        if (updated.url.startsWith("chrome-extension")) {
          browser.test.assertEq(browser.runtime.getURL(url), updated.url,
            `Expected value for extension page url`);
        } else {
          browser.test.assertEq(url, updated.url, `Expected value for tab.url`);
        }
      }

      await browser.tabs.remove(tab.id);
    }
    browser.test.sendMessage("done");
  }'''


class TabsCreateCookieStoreIdTest(FirefoxTest):

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-cookiestoreid-'))
        cls.https = Server(ROUTES, tls=certificate(cls.folder, 'example.com'))
        cls.host_rules = (f'MAP example.com:443 127.0.0.1:{cls.https.port}',)
        cls.browser_args = (*cls.browser_args, '--ignore-certificate-errors')
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.https.stop()

    def run_extension(self, background, manifest=None, files=None):
        extension = self.load_extension(manifest=manifest, background=background,
                                        files=files)
        extension.startup()
        extension.await_message('done')
        extension.unload()

    def test_01_no_cookies_permission(self):
        self.run_extension(JS(r'''async function background() {
      await browser.test.assertRejects(
        browser.tabs.create({ cookieStoreId: "firefox-container-1" }),
        /No permission for cookieStoreId/,
        "cookieStoreId requires cookies permission"
      );
      browser.test.sendMessage("done");
    }'''))

    def test_02_invalid_cookieStoreId(self):
        self.run_extension(JS(r'''async function background() {
      await browser.test.assertRejects(
        browser.tabs.create({ cookieStoreId: "not-firefox-container-1" }),
        /Illegal cookieStoreId/,
        "cookieStoreId must be valid"
      );

      await browser.test.assertRejects(
        browser.tabs.create({ cookieStoreId: "firefox-private" }),
        /Illegal to set private cookieStoreId in a non-private window/,
        "cookieStoreId cannot be private in a non-private window"
      );

      browser.test.sendMessage("done");
    }'''), manifest={'permissions': ['tabs', 'cookies']})

    def test_04_valid_cookieStoreId(self):
        self.run_extension(
            JS(VALID_BACKGROUND, json.dumps(VALID_TEST_CASES)),
            manifest={
                'permissions': ['tabs', 'cookies'],
            },
            files={
                'blank.html': '<html><head><meta charset="utf-8"></head></html>',
            })


class TabsCreateCookieStoreIdPermaPrivateTest(FirefoxTest):
    prefs = {'incognito': {'mode_availability': FORCED}}

    def test_03_perma_private_browsing_mode(self):
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={
                'permissions': ['tabs', 'cookies'],
            },
            background=JS(r'''async function background() {
      await browser.test.assertRejects(
        browser.tabs.create({ cookieStoreId: "firefox-container-1" }),
        /Illegal to set non-private cookieStoreId in a private window/,
        "cookieStoreId cannot be a container tab ID in perma-private browsing mode"
      );

      browser.test.sendMessage("done");
    }'''))
        extension.startup()
        extension.await_message('done')
        extension.unload()
