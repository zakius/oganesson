"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_scripting_executeScript_world.html.

The add-ons' code is Firefox's, as it is. https://test1.example.com/ is a
local server here (head_mochitest.py).
"""

from extension_test_utils import JS
from firefox.head_mochitest import MOCHITEST_HOST_PERMISSIONS, MochitestTest


class ScriptingExecuteScriptWorldTest(MochitestTest):

    def make_extension(self, manifest=None, **other_props):
        return self.load_extension(
            manifest={
                'manifest_version': 3,
                'permissions': ['scripting'],
                'host_permissions': [
                    *MOCHITEST_HOST_PERMISSIONS,
                    'https://example.com/',
                    # Used in `file_contains_iframe.html`
                    'https://example.org/',
                ],
                'granted_host_permissions': True,
                **(manifest or {}),
            },
            **other_props)

    def test_01_executeScript_main_world_files(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      const tabs = await browser.tabs.query({ active: true });
      browser.test.assertEq(1, tabs.length, "expected 1 tab");

      let results = await browser.scripting.executeScript({
        target: { tabId: tabs[0].id },
        files: ["main.js"],
        world: "MAIN",
      });
      browser.test.assertEq(undefined, results[0].error?.message, "No error");
      browser.test.assertEq(0, results[0].frameId, "got the expected frameId");
      browser.test.assertDeepEq(
        {
          varInPageReadByExt: "varInPage",
          thisIsGlobalThis: true,
          thisIsWindow: true,
          browserIsUndefined: true,
          evalBlockedMessage: "call to eval() blocked by CSP",
        },
        results[0].result,
        "executeScript with world:MAIN should run in the page's context"
      );

      browser.test.notifyPass("background-done");
    }'''),
            files={
                'main.js': JS('''() => {
        let evalBlockedMessage = "unexpectedly not blocked???";
        try {
          // eslint-disable-next-line no-eval
          eval("// CSP of file_simple_inline_script.html should block eval.");
        } catch (e) {
          evalBlockedMessage = e.message;
        }
        return {
          // varInPage is defined in file_simple_inline_script.html
          varInPageReadByExt: window.varInPage,
          thisIsGlobalThis: this === globalThis,
          thisIsWindow: this === window,
          browserIsUndefined: typeof browser == "undefined",
          evalBlockedMessage,
        };
      }'''),
            })

        tab = self.open_tab('https://test1.example.com/tests/toolkit/components/extensions/test/mochitest/file_simple_inline_script.html')

        extension.startup()
        extension.await_finish('background-done')
        extension.unload()

        self.browser.close_target(tab)

    def test_02_executeScript_main_world_func(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      const tabs = await browser.tabs.query({ active: true });
      browser.test.assertEq(1, tabs.length, "expected 1 tab");

      let results = await browser.scripting.executeScript({
        target: { tabId: tabs[0].id },
        func: () => {
          let evalBlockedMessage = "unexpectedly not blocked???";
          try {
            // eslint-disable-next-line no-eval
            eval("// CSP of file_simple_inline_script.html should block eval.");
          } catch (e) {
            evalBlockedMessage = e.message;
          }
          return {
            // varInPage is defined in file_simple_inline_script.html
            varInPageReadByExt: window.varInPage,
            thisIsGlobalThis: this === globalThis,
            thisIsWindow: this === window,
            browserIsUndefined: typeof browser == "undefined",
            evalBlockedMessage,
          };
        },
        world: "MAIN",
      });
      browser.test.assertEq(undefined, results[0].error?.message, "No error");
      browser.test.assertEq(0, results[0].frameId, "got the expected frameId");
      browser.test.assertDeepEq(
        {
          varInPageReadByExt: "varInPage",
          thisIsGlobalThis: true,
          thisIsWindow: true,
          browserIsUndefined: true,
          evalBlockedMessage: "call to eval() blocked by CSP",
        },
        results[0].result,
        "executeScript with world:MAIN should run in the page's context"
      );

      browser.test.notifyPass("background-done");
    }'''))

        tab = self.open_tab('https://test1.example.com/tests/toolkit/components/extensions/test/mochitest/file_simple_inline_script.html')

        extension.startup()
        extension.await_finish('background-done')
        extension.unload()

        self.browser.close_target(tab)

    def test_03_executeScript_anonymous_filename(self):
        extension = self.make_extension(
            background=JS(r'''async function background() {
      const BACKGROUND_SCRIPT_URL =
        browser.runtime.getManifest().background.scripts[0];
      const tabs = await browser.tabs.query({ active: true });
      browser.test.assertEq(1, tabs.length, "expected 1 tab");

      function funcExtractFilename() {
        let error = new Error();
        return {
          fileName: error.fileName,
          // We only care about file names, so strip line and column numbers.
          stack: error.stack.replaceAll(/:\d+:\d+/g, ""),
        };
      }

      // Verify that the script source cannot be exfiltrated by the MAIN world
      // script. If it were to be possible, then a script on the web page can
      // do the same, which is undesirable because of fingerprinting and script
      // source secrecy.

      let results = await browser.scripting.executeScript({
        target: { tabId: tabs[0].id },
        func: funcExtractFilename,
        world: "MAIN",
      });
      browser.test.assertEq(undefined, results[0].error?.message, "No error");
      browser.test.assertDeepEq(
        {
          fileName: "<anonymous code>",
          stack: "funcExtractFilename@<anonymous code>\n@<anonymous code>\n",
        },
        results[0].result,
        "executeScript with world:MAIN & code should not leak the extension URL"
      );

      results = await browser.scripting.executeScript({
        target: { tabId: tabs[0].id },
        files: ["file_leak_me.js"],
        world: "MAIN",
      });
      browser.test.assertEq(undefined, results[0].error?.message, "No error");
      browser.test.assertDeepEq(
        {
          fileName: "<anonymous code>",
          stack: "fileExtractFilename@<anonymous code>\n@<anonymous code>\n",
        },
        results[0].result,
        "executeScript with world:MAIN & file should not leak the extension URL"
      );

      // Same tests, but with world: "ISOLATED". Since the world is isolated,
      // it does not really matter what the values are, but just to verify that
      // the value is sane, check its value.
      results = await browser.scripting.executeScript({
        target: { tabId: tabs[0].id },
        func: funcExtractFilename,
        world: "ISOLATED",
      });
      browser.test.assertEq(undefined, results[0].error?.message, "No error");
      browser.test.assertDeepEq(
        {
          fileName: "sandbox eval code",
          stack: `funcExtractFilename@sandbox eval code
@sandbox eval code
Async*background@${BACKGROUND_SCRIPT_URL}
async*@${BACKGROUND_SCRIPT_URL}
`
        },
        results[0].result,
        "executeScript with world:ISOLATED & code may expose extension URLs"
      );

      results = await browser.scripting.executeScript({
        target: { tabId: tabs[0].id },
        files: ["file_leak_me.js"],
        world: "ISOLATED",
      });
      browser.test.assertEq(undefined, results[0].error?.message, "No error");
      browser.test.assertDeepEq(
        {
          fileName: location.origin + "/file_leak_me.js",
          stack: `fileExtractFilename@${location.origin}/file_leak_me.js
@${location.origin}/file_leak_me.js
Async*background@${BACKGROUND_SCRIPT_URL}
async*@${BACKGROUND_SCRIPT_URL}
`,
        },
        results[0].result,
        "executeScript with world:ISOLATED & file may expose extension URLs"
      );

      browser.test.notifyPass("background-done");
    }'''),
            files={
                'file_leak_me.js': JS(r'''function fileExtractFilename() {
        let error = new Error();
        return {
          fileName: error.fileName,
          // We only care about file names, so strip line and column numbers.
          stack: error.stack.replaceAll(/:\d+:\d+/g, ""),
        };
      }'''),
            })

        tab = self.open_tab('https://test1.example.com/tests/toolkit/components/extensions/test/mochitest/file_simple_inline_script.html')

        extension.startup()
        extension.await_finish('background-done')
        extension.unload()

        self.browser.close_target(tab)

    def test_04_executeScript_invalid_world(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      browser.test.assertThrows(
        () => {
          browser.scripting.executeScript({
            target: { tabId: 123 },
            func: () => {},
            world: "USER_SCRIPT",
          });
        },
        /world: Invalid enumeration value "USER_SCRIPT"/,
        "executeScript should throw when an invalid world is passed"
      );

      browser.test.notifyPass("background-done");
    }'''))

        extension.startup()
        extension.await_finish('background-done')
        extension.unload()

    def test_05_executeScript_isolated_world(self):
        extension = self.make_extension(
            manifest={'browser_specific_settings': {'gecko': {'id': '@isolated-addon-id'}}},
            background=JS('''async function background() {
      const tabs = await browser.tabs.query({ active: true });
      browser.test.assertEq(1, tabs.length, "expected 1 tab");

      let results = await browser.scripting.executeScript({
        target: { tabId: tabs[0].id },
        func: () => {
          globalThis.defaultWorldVar = browser.runtime.id;
          return "default world";
        },
      });

      browser.test.assertEq(
        1,
        results.length,
        "got expected number of results"
      );
      browser.test.assertEq(
        "default world",
        results[0].result,
        "got expected return value"
      );

      results = await browser.scripting.executeScript({
        target: { tabId: tabs[0].id },
        func: () => {
          return `isolated: ${browser.runtime.id}; existing default var: ${typeof defaultWorldVar}`;
        },
        world: "ISOLATED",
      });

      browser.test.assertEq(
        1,
        results.length,
        "got expected number of results"
      );
      browser.test.assertEq(
        "isolated: @isolated-addon-id; existing default var: string",
        results[0].result,
        "got expected return value"
      );

      browser.test.notifyPass("execute-script");
    }'''))

        tab = self.open_tab('https://test1.example.com/tests/toolkit/components/extensions/test/mochitest/file_sample.html')

        extension.startup()
        extension.await_finish('execute-script')
        extension.unload()

        self.browser.close_target(tab)

    def test_06_execution_world_constants(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      browser.test.assertDeepEq(
        {
          ISOLATED: "ISOLATED",
          MAIN: "MAIN",
        },
        browser.scripting.ExecutionWorld,
        "expected scripting.ExecutionWorld to be defined"
      );

      browser.test.notifyPass("background-done");
    }'''))

        extension.startup()
        extension.await_finish('background-done')
        extension.unload()
