"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_userScripts_execute_world.html.

The add-ons' code is Firefox's. https://test1.example.com/ is a local server
here (head_mochitest.py). The user turns on "Allow User Scripts" first
(head_userScripts.py).

What differs from Firefox's test:

- An error's stack has the engine's own form, and only Gecko's errors have a
  fileName. So the test looks for the function and the add-on's address in the
  stack.
- The errors of a worldId are Chromium's.
- browser.runtime of a user script has more members than connect() and
  sendMessage() here, so the test looks only for these.
- Left out: connect(null, ...), a null in place of the extension ID.
"""

from extension_test_utils import JS
from firefox.head_mochitest import MOCHITEST_HOST_PERMISSIONS, MochitestTest
from firefox.head_userScripts import load_user_scripts_extension

FILES = 'https://test1.example.com/tests/toolkit/components/extensions/test/mochitest'
EXTRACT_FILENAME = '''function extractFilename() {
        const error = new Error();
        return error.stack;
      }'''


class UserScriptsExecuteWorldTest(MochitestTest):

    def make_extension(self, background, files=None):
        return load_user_scripts_extension(self, {
            'host_permissions': [
                *MOCHITEST_HOST_PERMISSIONS,
                'https://example.com/',
                # Used in `file_contains_iframe.html`
                'https://example.org/',
            ],
            'granted_host_permissions': True,
        }, background=background, files=files)

    def check_execute_anonymous_filename(self, script_type, js):
        extension = self.make_extension(
            JS(r'''async function background() {
      const msgPromise = new Promise((resolve, reject) =>
        browser.test.onMessage.addListener((msg, opts) => {
          if (msg === "execute") {
            return resolve(opts);
          }
          reject("invalid message received");
        })
      );

      browser.test.sendMessage("bgpage:ready");

      const { type, js } = await msgPromise;

      const tabs = await browser.tabs.query({ active: true });
      browser.test.assertEq(1, tabs.length, "expected 1 tab");

      await new Promise(resolve => {
        browser.test.withHandlingUserInput(() => {
          resolve(
            browser.permissions.request({ permissions: ["userScripts"] })
          );
        });
      });

      // Verify that the script source cannot be exfiltrated by the MAIN world
      // script. If it were to be possible, then a script on the web page can
      // do the same, which is undesirable because of fingerprinting and script
      // source secrecy.
      let results = await browser.userScripts.execute({
        target: { tabId: tabs[0].id },
        js,
        world: "MAIN",
      });
      browser.test.assertDeepEq(undefined, results[0].error, "No error");
      browser.test.assertTrue(
        results[0].result.includes("extractFilename"),
        `the stack has the function: ${results[0].result}`
      );
      browser.test.assertFalse(
        results[0].result.includes(location.host),
        `execute with world:MAIN & ${type} should not leak the extension URL`
      );

      // Same tests, but with world: "USER_SCRIPT". Since the world is isolated,
      // it does not really matter what the values are, but just to verify that
      // the value is sane, check its value.
      results = await browser.userScripts.execute({
        target: { tabId: tabs[0].id },
        js,
        world: "USER_SCRIPT",
      });

      browser.test.assertDeepEq(undefined, results[0].error, "No error");
      browser.test.assertTrue(
        results[0].result.includes(
          type === "file"
            ? `${location.origin}/file_leak_me.js`
            : "extractFilename"
        ),
        `execute with world:USER_SCRIPT & ${type} may expose extension URLs`
      );

      browser.test.notifyPass("background-done");
    }'''),
            files={'file_leak_me.js': JS(EXTRACT_FILENAME)})

        tab = self.open_tab(f'{FILES}/file_simple_inline_script.html')

        extension.startup()
        extension.await_message('bgpage:ready')
        extension.send_message('execute', {'type': script_type, 'js': js})
        extension.await_finish('background-done')
        extension.unload()

        self.browser.close_target(tab)

    def test_01_execute_anonymous_filename_file(self):
        self.check_execute_anonymous_filename('file', [{'file': 'file_leak_me.js'}])

    def test_02_execute_anonymous_filename_code(self):
        self.check_execute_anonymous_filename('code', [{'code': f'({EXTRACT_FILENAME})()'}])

    def test_03_execute_invalid_world(self):
        extension = self.make_extension(JS(r'''async function background() {
      await new Promise(resolve => {
        browser.test.withHandlingUserInput(() => {
          resolve(
            browser.permissions.request({ permissions: ["userScripts"] })
          );
        });
      });

      browser.test.assertThrows(
        () =>
          browser.userScripts.execute({
            target: { tabId: 123 },
            js: [{ code: "'Unexpected execution';" }],
            world: "ISOLATED",
          }),
        /world: Invalid enumeration value "ISOLATED"/,
        "execute should throw when an invalid world is passed"
      );

      await browser.test.assertRejects(
        browser.userScripts.execute({
          target: { tabId: 123 },
          js: [{ code: "'Unexpected execution';" }],
          worldId: "_RESERVED_WORLD_IDENTIFIER",
        }),
        "World IDs beginning with '_' are reserved.",
        "execute should throw when a reserved worldId is passed"
      );

      const oversizedWorldId = "X".repeat(257);
      await browser.test.assertRejects(
        browser.userScripts.execute({
          target: { tabId: 123 },
          js: [{ code: "'Unexpected execution';" }],
          worldId: oversizedWorldId,
        }),
        "World IDs must be at most 256 characters.",
        "execute should throw when the worldId exceeds the character limit"
      );

      browser.test.notifyPass("background-done");
    }'''))
        extension.startup()
        extension.await_finish('background-done')
        extension.unload()

    def test_04_execute_user_script_world(self):
        extension = self.make_extension(JS(r'''async function background() {
      await new Promise(resolve => {
        browser.test.withHandlingUserInput(() => {
          resolve(
            browser.permissions.request({ permissions: ["userScripts"] })
          );
        });
      });

      const tabs = await browser.tabs.query({ active: true });
      browser.test.assertEq(1, tabs.length, "expected 1 tab");

      // check whether browser API is undefined without properly configured world
      {
        const results = await browser.userScripts.execute({
          target: { tabId: tabs[0].id },
          js: [{ code: "browser" }],
          world: "USER_SCRIPT",
        });

        browser.test.assertEq(
          1,
          results.length,
          "got expected number of results"
        );
        browser.test.assertEq(
          undefined,
          results[0].result,
          "got expected return value"
        );
      }

      // check whether script does have access to a limited set of browser.runtime APIs
      {
        await browser.userScripts.configureWorld({
          worldId: "worldWithMessaging",
          messaging: true,
        });

        const messagePromise = new Promise(resolve =>
          browser.runtime.onUserScriptMessage.addListener(resolve)
        );
        const connectPromise = new Promise(resolve =>
          browser.runtime.onUserScriptConnect.addListener(resolve)
        );

        const results = await browser.userScripts.execute({
          target: { tabId: tabs[0].id },
          js: [
            {
              code: `
              browser.runtime.sendMessage("messageFromUserScript");
              browser.runtime.connect({ name: "connectFromUserScript" });
              ["connect", "sendMessage"].filter(name => name in browser.runtime);
            `,
            },
          ],
          // Note: The execution happens in a fresh world thus the
          // previously configureWorld call should have exposed the messaging API
          worldId: "worldWithMessaging",
        });

        browser.test.assertEq(
          1,
          results.length,
          "got expected number of results"
        );
        browser.test.assertDeepEq(undefined, results[0].error, "No error");
        browser.test.assertDeepEq(
          ["connect", "sendMessage"],
          results[0].result,
          "got expected return value"
        );
        browser.test.assertEq(
          "messageFromUserScript",
          await messagePromise,
          "got expected message"
        );
        browser.test.assertEq(
          "connectFromUserScript",
          (await connectPromise).name,
          "got expected port name"
        );
      }

      // check whether global variables can be accessed across execution calls
      {
        await browser.userScripts.execute({
          target: { tabId: tabs[0].id },
          js: [
            {
              code: 'globalThis.defaultWorldVar = "valueFromPreviousUserScript";',
            },
          ],
          world: "USER_SCRIPT",
        });
        // this sets the variable in a different world so it should not affect
        // the value in the default world
        await browser.userScripts.execute({
          target: { tabId: tabs[0].id },
          js: [
            {
              code: 'globalThis.defaultWorldVar = "valueFromOtherWorld";',
            },
          ],
          worldId: "worldWithMessaging",
        });
        const results = await browser.userScripts.execute({
          target: { tabId: tabs[0].id },
          js: [
            {
              code: "defaultWorldVar;",
            },
          ],
          // world defaults to USER_SCRIPT
        });

        browser.test.assertEq(
          1,
          results.length,
          "got expected number of results"
        );
        browser.test.assertEq(
          "valueFromPreviousUserScript",
          results[0].result,
          "got expected return value"
        );
      }

      browser.test.notifyPass("execute-script");
    }'''))

        tab = self.open_tab(f'{FILES}/file_sample.html')

        extension.startup()
        extension.await_finish('execute-script')
        extension.unload()

        self.browser.close_target(tab)

    def test_05_execution_world_constants(self):
        extension = self.make_extension(JS(r'''async function background() {
      await new Promise(resolve => {
        browser.test.withHandlingUserInput(() => {
          resolve(
            browser.permissions.request({ permissions: ["userScripts"] })
          );
        });
      });

      browser.test.assertDeepEq(
        {
          USER_SCRIPT: "USER_SCRIPT",
          MAIN: "MAIN",
        },
        browser.userScripts.ExecutionWorld,
        "expected userScripts.ExecutionWorld to be defined"
      );

      browser.test.notifyPass("background-done");
    }'''))
        extension.startup()
        extension.await_finish('background-done')
        extension.unload()

    def test_06_execute_with_registered_script_world(self):
        extension = self.make_extension(JS(r'''async function background() {
      await new Promise(resolve => {
        browser.test.withHandlingUserInput(() => {
          resolve(
            browser.permissions.request({ permissions: ["userScripts"] })
          );
        });
      });

      const testData = [
        {
          title:
            "executed code should share the same world as the registered script",
          worldId: "", // default world
        },
        {
          title:
            "executed code should share the same world as the registered script",
          worldId: "CUSTOM_WORLD",
        },
      ];

      // wait for the injection of all registered scripts using the messaging API
      const registeredScriptsExecuted = new Promise(resolve => {
        let i = 0;
        browser.runtime.onUserScriptMessage.addListener(msg => {
          if (msg === `done` && ++i === testData.length) {
            resolve();
          }
        });
      });

      for (const [index, { worldId }] of testData.entries()) {
        await browser.userScripts.configureWorld({
          worldId,
          messaging: true,
        });
        await browser.userScripts.register([
          {
            id: index.toString(),
            js: [
              {
                code: `
            var globalVar${index} = true;
            browser.runtime.sendMessage("done");
          `,
              },
            ],
            matches: [
              "*://test1.example.com/tests/toolkit/components/extensions/test/mochitest/file_sample.html",
            ],
            worldId,
          },
        ]);
      }

      const { id: tabId } = await browser.tabs.create({
        url: "https://test1.example.com/tests/toolkit/components/extensions/test/mochitest/file_sample.html",
        active: true,
      });
      await registeredScriptsExecuted;

      for (const [index, { title, worldId }] of testData.entries()) {
        const results = await browser.userScripts.execute({
          target: { tabId },
          js: [{ code: `globalVar${index};` }],
          worldId,
        });
        browser.test.assertTrue(results[0].result, title);
      }

      await browser.tabs.remove(tabId);
      browser.test.notifyPass("background-done");
    }'''))
        extension.startup()
        extension.await_finish('background-done')
        extension.unload()
