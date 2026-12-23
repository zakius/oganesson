"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_scripting_executeScript_null_principal.html.

The add-ons' code is Firefox's, as it is. https://example.com/ is a local
server here, and clickBrowserAction() a real click on the add-on's toolbar
button (head_mochitest.py). The button has no popup, so there is none to
close.
"""

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest


class ScriptingExecuteScriptNullPrincipalTest(MochitestTest):

    def test_01_executeScript_with_sandboxed_iframes(self):
        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
                'permissions': ['scripting'],
                'host_permissions': ['https://example.com/*'],
                'granted_host_permissions': True,
                'browser_specific_settings': {'gecko': {'id': '@executeScript-in-sandbox'}},
            },
            background=JS('''async function background() {
      const tabs = await browser.tabs.query({ active: true });
      browser.test.assertEq(1, tabs.length, "expected 1 tab");

      const target = { tabId: tabs[0].id, allFrames: true };

      await browser.scripting.insertCSS({
        target,
        css: "body { color: rgb(123, 45, 67); }",
      });
      // Add and remove CSS to verify that removeCSS works.
      await browser.scripting.insertCSS({
        target,
        css: "body { color: rgb(98, 76, 54); }",
      });
      await browser.scripting.removeCSS({
        target,
        css: "body { color: rgb(98, 76, 54); }",
      });
      // Now we should only have the initial code from insertCSS.

      let results = await browser.scripting.executeScript({
        target,
        func: () => {
          let frameDepth = 0;
          for (let w = window; w !== top; w = w.parent) {
            frameDepth++;
          }
          browser.test.assertEq(
            "rgb(123, 45, 67)",
            getComputedStyle(document.body).color,
            "insertCSS should have succeeded in frame " + frameDepth
          );
          return { frameDepth, origin, url: document.URL };
        },
      });
      results.sort((a, b) =>  a.result?.frameDepth - b.result?.frameDepth);
      results = results.map((r, i) => {
        browser.test.assertDeepEq(undefined, r.error, `No error at ${i}`);
        return r.result;
      });

      browser.test.assertDeepEq(
        [
          {
            frameDepth: 0,
            origin: "https://example.com",
            url: "https://example.com/tests/toolkit/components/extensions/test/mochitest/file_with_iframe_sandbox.html",
          },
          {
            frameDepth: 1,
            origin: "null",
            url: "about:srcdoc",
          },
          {
            frameDepth: 2,
            origin: "null",
            url: "data:text/html,<iframe sandbox></iframe>",
          },
          {
            frameDepth: 3,
            origin: "null",
            url: "about:blank",
          },
        ],
        results,
        "expected origins and URLs in frames"
      );

      browser.test.notifyPass("execute-script");
    }'''))

        tab = self.open_tab('https://example.com/tests/toolkit/components/extensions/test/mochitest/file_with_iframe_sandbox.html')

        extension.startup()
        extension.await_finish('execute-script')
        extension.unload()

        self.browser.close_target(tab)

    def check_active_tab_execute_script(self, manifest_version):
        extension = self.load_extension(
            manifest={
                'manifest_version': manifest_version,
                'browser_action' if manifest_version == 2 else 'action': {},
                'permissions': ['scripting', 'activeTab'],
                'browser_specific_settings': {'gecko': {'id': '@executeScript-activeTab'}},
            },
            background=JS('''function background() {
      browser.action ??= browser.browserAction; // Polyfill for MV2.
      browser.action.onClicked.addListener(async tab => {
        let results = await browser.scripting.executeScript({
          target: { tabId: tab.id, allFrames: true },
          func: () => {
            let frameDepth = 0;
            for (let w = window; w !== top; w = w.parent) {
              frameDepth++;
            }
            return { frameDepth, origin, url: document.URL };
          },
        });
        results.sort((a, b) =>  a.result?.frameDepth - b.result?.frameDepth);
        results = results.map((r, i) => {
          browser.test.assertDeepEq(undefined, r.error, `No error at ${i}`);
          return r.result;
        });

        const expectedResults = [
          {
            frameDepth: 0,
            origin: "https://example.com",
            url: "https://example.com/tests/toolkit/components/extensions/test/mochitest/file_with_iframe_sandbox.html",
          },
          {
            frameDepth: 1,
            origin: "null",
            url: "about:srcdoc",
          },
          {
            frameDepth: 2,
            origin: "null",
            url: "data:text/html,<iframe sandbox></iframe>",
          },
          {
            frameDepth: 3,
            origin: "null",
            url: "about:blank",
          },
        ];

        if (browser.runtime.getManifest().manifest_version === 2) {
          // activeTab in MV2 grants access to all frames.
          browser.test.assertDeepEq(
            expectedResults,
            results,
            "activeTab grants access to all sandboxed frames (MV2)"
          );
        } else {
          // All frames have an opaque origin, and are thus not same-origin to
          // the top. In MV3, activeTab only grants access to same-origin
          // frames.
          browser.test.assertDeepEq(
            expectedResults.slice(0, 1),
            results,
            "activeTab excludes sandboxed, cross-origin frames (MV3)"
          );
        }

        browser.test.notifyPass("execute-script");
      });
    }'''))

        tab = self.open_tab('https://example.com/tests/toolkit/components/extensions/test/mochitest/file_with_iframe_sandbox.html')

        extension.startup()
        self.click_browser_action(extension, tab)
        extension.await_finish('execute-script')
        extension.unload()

        self.browser.close_target(tab)

    def test_02_activeTab_executeScript_sandboxed_frames_mv2(self):
        self.check_active_tab_execute_script(2)

    def test_03_activeTab_executeScript_sandboxed_frames_mv3(self):
        self.check_active_tab_execute_script(3)
