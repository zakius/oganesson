"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_windows_create_url.js.

The add-on's code is Firefox's, but that create() also sees a window whose tabs
have loaded before windows.create() answers, and that tab.url has another
add-on's page at chrome-extension:. An add-on sees only its own addresses at
moz-extension:.

Left out: the URLs of the add-ons' protocol_handlers (ext+foo:, ext+bar:), alone
and in the lists, and the prompts they show: this browser doesn't have the
manifest key."""

from extension_test_utils import JS, FirefoxTest


class WindowsCreateUrlTest(FirefoxTest):

    def test_01_testWindowCreate(self):
        page_ext = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'page@mochitest'}},
            },
            files={
                'page.html': '''<html><head>
          <meta charset="utf-8">
        </head></html>''',
            })
        page_ext.startup()

        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
            },
            background=JS('''async function background(OTHER_PAGE) {
    browser.test.log(`== using ${OTHER_PAGE}`);
    const EXTENSION_URL = browser.runtime.getURL("test.html");

    let windows = new (class extends Map {
      // eslint-disable-line new-parens
      get(id) {
        if (!this.has(id)) {
          let window = {
            tabs: new Map(),
          };
          window.promise = new Promise(resolve => {
            window.resolvePromise = resolve;
          });

          this.set(id, window);
        }

        return super.get(id);
      }
    })();

    browser.tabs.onUpdated.addListener((tabId, changed, tab) => {
      if (changed.status == "complete" && tab.url !== "about:blank") {
        let window = windows.get(tab.windowId);
        window.tabs.set(tab.index, tab);

        if (window.tabs.size === window.expectedTabs) {
          browser.test.log("resolving a window load");
          window.resolvePromise(window);
        }
      }
    });

    async function create(options) {
      browser.test.log(`creating window for ${options.url}`);
      // Note: may reject
      let window = await browser.windows.create(options);
      let win = windows.get(window.id);
      win.id = window.id;

      win.expectedTabs = Array.isArray(options.url) ? options.url.length : 1;
      if (win.tabs.size === win.expectedTabs) {
        win.resolvePromise(win);
      }

      return win.promise;
    }

    let TEST_SETS = [
      {
        name: "Single, relative URL",
        url: "test.html",
        expect: [EXTENSION_URL],
      },
      {
        name: "Single, absolute, extension URL",
        url: EXTENSION_URL,
        expect: [EXTENSION_URL],
      },
      {
        // This is primarily for backwards-compatibility, to allow extensions
        // to open other home pages. This test case opens the home page
        // explicitly; the implicit case (windows.create({}) without URL) is at
        // browser_ext_chrome_settings_overrides_home.js.
        name: "Single, absolute, other extension URL",
        url: OTHER_PAGE,
        expect: [OTHER_PAGE.replace("moz-", "chrome-")],
      },
      {
        // This is oddly inconsistent with the non-array case, but here we are
        // intentionally stricter because of lesser backwards-compatibility
        // concerns.
        name: "Array, absolute, other extension URL",
        url: [OTHER_PAGE],
        expectError: `Illegal URL: ${OTHER_PAGE}`,
      },
      {
        name: "Single, about:blank",
        // Added "?" after "about:blank" because the test's tab load detection
        // ignores about:blank.
        url: "about:blank?",
        expect: ["about:blank?"],
      },
      {
        name: "multiple urls",
        url: ["test.html", EXTENSION_URL],
        expect: [EXTENSION_URL, EXTENSION_URL],
      },
      {
        name: "Reject array of own allowed URLs and other moz-extension:-URL",
        url: [EXTENSION_URL, "about:blank?#", OTHER_PAGE],
        expectError: `Illegal URL: ${OTHER_PAGE}`,
      },
      {
        name: "Single, about:robots",
        url: "about:robots",
        expectError: "Illegal URL: about:robots",
      },
      {
        name: "Array containing about:robots",
        url: ["about:robots"],
        expectError: "Illegal URL: about:robots",
      },
    ];
    async function checkCreateResult({ status, value, reason }, testCase) {
      const window = status === "fulfilled" ? value : null;
      try {
        if (testCase.expectError) {
          let error = reason?.message;
          browser.test.assertEq(testCase.expectError, error, testCase.name);
        } else {
          let tabUrls = [];
          for (let [tabIndex, tab] of window.tabs) {
            tabUrls[tabIndex] = tab.url;
          }
          browser.test.assertDeepEq(testCase.expect, tabUrls, testCase.name);
        }
      } catch (e) {
        browser.test.fail(`Unexpected failure in ${testCase.name} :: ${e}`);
      } finally {
        // Close opened windows, whether they were expected or not.
        if (window) {
          await browser.windows.remove(window.id);
        }
      }
    }
    try {
      let promises = [];
      for (let testSet of TEST_SETS) {
        try {
          let testPromise = create({ url: testSet.url });
          promises.push(testPromise);
          // Bug 1869385 - we need to await each window opening sequentially.
          // The events we check for depend on paint finishing,
          // which won't happen if the window is occluded before it finishes
          // loading.
          await testPromise;
        } catch (e) {
          // Some of these calls are expected to fail,
          // which we verify when calling checkCreateResult below.
        }
      }
      const results = await Promise.allSettled(promises);
      await Promise.all(
        TEST_SETS.map((t, i) => checkCreateResult(results[i], t))
      );
      browser.test.notifyPass("window-create-url");
    } catch (e) {
      browser.test.fail(`${e} :: ${e.stack}`);
      browser.test.notifyFail("window-create-url");
    }
  }''', f'"moz-extension://{page_ext.id}/page.html"'),
            files={
                'test.html': '<!DOCTYPE html><html><head><meta charset="utf-8"></head><body></body></html>',
            })
        extension.startup()
        extension.await_finish('window-create-url', 60)
        extension.unload()
        page_ext.unload()
