"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_scripting_executeScript_injectImmediately.html.

The add-ons' code is Firefox's, as it is. https://test1.example.com/ is a
local server here (head_mochitest.py), which slows file_slowed_document.sjs as
Firefox's does.
"""

from extension_test_utils import JS
from firefox.head_mochitest import MOCHITEST_HOST_PERMISSIONS, MochitestTest


class ScriptingExecuteScriptInjectImmediatelyTest(MochitestTest):

    def make_extension(self, manifest=None, **other_props):
        return self.load_extension(
            manifest={
                'manifest_version': 3,
                'permissions': ['scripting'],
                'host_permissions': [
                    *MOCHITEST_HOST_PERMISSIONS,
                    # Used in `file_contains_iframe.html`
                    'https://example.org/',
                ],
                'granted_host_permissions': True,
                **(manifest or {}),
            },
            **other_props)

    def test_01_executeScript_injectImmediately(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      const tabs = await browser.tabs.query({ active: true });
      const tabId = tabs[0].id;

      let onUpdatedPromise = (tabId, url, status) => {
        return new Promise(resolve => {
          browser.tabs.onUpdated.addListener(function listener(_, changed, tab) {
            if (tabId == tab.id && changed.status == status && tab.url == url) {
              browser.tabs.onUpdated.removeListener(listener);
              resolve();
            }
          });
        });
      };

      const url = [
        "https://test1.example.com/tests/toolkit/components/extensions/test/mochitest/",
        `file_slowed_document.sjs?with-iframe&r=${Math.random()}`,
      ].join("");
      const loadingPromise = onUpdatedPromise(tabId, url, "loading");
      const completePromise = onUpdatedPromise(tabId, url, "complete");

      await browser.tabs.update(tabId, { url });
      await loadingPromise;

      const func = () => {
        window.counter = (window.counter || 0) + 1;

        return window.counter;
      };

      let results = await Promise.all([
        // counter = 1
        browser.scripting.executeScript({
          target: { tabId },
          func,
          injectImmediately: true,
        }),
        // counter = 3
        browser.scripting.executeScript({
          target: { tabId },
          func,
          injectImmediately: false,
        }),
        // counter = 4
        browser.scripting.executeScript({
          target: { tabId },
          func,
          // `injectImmediately` is `false` by default
        }),
        // counter = 2
        browser.scripting.executeScript({
          target: { tabId },
          func,
          injectImmediately: true,
        }),
        // counter = 5
        browser.scripting.executeScript({
          target: { tabId },
          func,
          injectImmediately: false,
        }),
      ]);
      browser.test.assertEq(
        5,
        results.length,
        "got expected number of results"
      );
      browser.test.assertEq(
        "1 3 4 2 5",
        results.map(res => res[0].result).join(" "),
        `got expected results: ${JSON.stringify(results)}`
      );

      await completePromise;

      browser.test.notifyPass("execute-script");
    }'''))

        tab = self.open_tab('https://test1.example.com/')

        extension.startup()
        extension.await_finish('execute-script')
        extension.unload()

        self.browser.close_target(tab)

    def test_02_executeScript_injectImmediately_after_document_idle(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      const tabs = await browser.tabs.query({ active: true });
      browser.test.assertEq(1, tabs.length, "expected 1 tab");

      const tabId = tabs[0].id;

      const func = () => {
        window.counter = (window.counter || 0) + 1;

        return window.counter;
      };

      let results = await Promise.all([
        browser.scripting.executeScript({
          target: { tabId },
          func,
          injectImmediately: true,
        }),
        browser.scripting.executeScript({
          target: { tabId },
          func,
          injectImmediately: false,
        }),
        browser.scripting.executeScript({
          target: { tabId },
          func,
          // `injectImmediately` is `false` by default
        }),
        browser.scripting.executeScript({
          target: { tabId },
          func,
          injectImmediately: true,
        }),
        browser.scripting.executeScript({
          target: { tabId },
          func,
          injectImmediately: false,
        }),
      ]);
      browser.test.assertEq(
        5,
        results.length,
        "got expected number of results"
      );
      browser.test.assertEq(
        "1 2 3 4 5",
        results.map(res => res[0].result).join(" "),
        `got expected results: ${JSON.stringify(results)}`
      );

      browser.test.notifyPass("execute-script");
    }'''))

        tab = self.open_tab('https://test1.example.com/tests/toolkit/components/extensions/test/mochitest/file_contains_iframe.html')

        extension.startup()
        extension.await_finish('execute-script')
        extension.unload()

        self.browser.close_target(tab)
