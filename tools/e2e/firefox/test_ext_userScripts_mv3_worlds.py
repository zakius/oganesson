"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_userScripts_mv3_worlds.js.

The add-ons' code is Firefox's, but a user script has no wrappedJSObject here
(webextensions/README.md in dubna), so it writes its results to the document's
data attributes, which every world shares. The user turns on "Allow User
Scripts" first (head_userScripts.py).

What differs from Firefox's test:

- The errors of a worldId of another type, and of a blocked eval(), are
  Chromium's.
- window.eval() of a user script runs in the script's own world, not in the
  page's, so that check is left out.
"""

import json

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import DUMMY
from firefox.head_userScripts import grant_user_scripts
from harness import wait_for


class UserScriptsMv3WorldsTest(FirefoxTest):
    hosts = ('example.com', 'example.net')
    routes = {'/dummy': DUMMY}

    def start(self, extension_id, background, files=None, host_permissions=('*://example.com/*',)):
        grant_user_scripts(self, extension_id)
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': extension_id}},
                'manifest_version': 3,
                'optional_permissions': ['userScripts'],
                'host_permissions': list(host_permissions),
            },
            background=background, files=files)
        extension.startup()
        return extension

    def test_01_default_USER_SCRIPT_world_behavior(self):
        extension = self.start(
            '@default_USER_SCRIPT_world_behavior',
            JS(r'''async function background() {
      await browser.userScripts.register([
        {
          id: "world global checker",
          matches: ["*://example.com/dummy"],
          js: [{ file: "world_checker.js" }],
          runAt: "document_start",
          world: "USER_SCRIPT",
        },
      ]);
      browser.test.sendMessage("registered");
    }'''),
            files={
                'world_checker.js': JS(r'''() => {
        // Unlike ISOLATED, USER_SCRIPT world cannot access extension APIs.
        const results = [typeof browser === "undefined"];

        // Unlike MAIN, USER_SCRIPT world's default CSP blocks eval.
        try {
          // eslint-disable-next-line no-eval
          eval("throw new Error('eval executed unexpectedly???')");
        } catch (e) {
          results.push(e.message);
        }
        document.documentElement.dataset.results = JSON.stringify(results);
      }'''),
            })
        extension.await_message('registered')

        page = self.open_tab('http://example.com/dummy')
        results = json.loads(page.eval('document.documentElement.dataset.results'))
        self.browser.close_target(page)
        self.is_(results[0], True, 'browser (extension APIs) should be undefined')
        self.check('Content Security Policy' in results[1],
                   f'eval() should be blocked by default in the USER_SCRIPT world: {results[1]}')

        extension.unload()

    def test_02_multiple_scripts_share_same_default_world(self):
        extension = self.start('@multiple_scripts_share_same_default_world',
                               JS(r'''async function background() {
      await browser.userScripts.register([
        // The document_start script always runs first, which initializes the
        // middle string that the document_end scripts will prepend/append to,
        // as a sign of execution.
        // The expected value of data-r below is independent of the
        // execution order of the two blocks of document_end scripts. Test
        // coverage on actual execution order of separate scripts is provided
        // further below by test_default_and_many_non_default_worldIds.
        {
          id: "first scripts",
          matches: ["*://example.com/dummy"],
          js: [
            // All js within one script are guaranteed to run in order, and
            // they should run in the same default sandbox.
            { code: `var a = "";` },
            { code: `a += "1";` },
            { code: `a += "2";` },
            { code: `a += "3";` },
            { code: `a += "4";` },
            { code: `a += "5";` },
            // Prepends a to x, and expose in web page as variable "r".
            { code: `var x = x || ""; x = a + x; document.documentElement.dataset.r=x` },
          ],
          runAt: "document_end",
        },
        {
          id: "separate scripts",
          matches: ["*://example.com/dummy"],
          js: [
            { code: `var b = "";` },
            { code: `b += "6";` },
            { code: `b += "7";` },
            { code: `b += "8";` },
            { code: `b += "9";` },
            // Appends a to x, and expose in web page as variable "r".
            { code: `var x = x || ""; x = x + b; document.documentElement.dataset.r=x` },
          ],
          runAt: "document_end",
        },
        {
          id: "document_start, runs before other document_end scripts",
          matches: ["*://example.com/dummy"],
          // The other scripts prepend and append, and this becomes the middle.
          js: [{ code: `var x = x || "_"; document.documentElement.dataset.r=x` }],
          runAt: "document_start",
        },
      ]);
      browser.test.sendMessage("registered");
    }'''))
        extension.await_message('registered')

        page = self.open_tab('http://example.com/dummy')
        # 10 is the length of '12345_6789', the expected value of r.
        wait_for(lambda: page.eval('document.documentElement.dataset.r?.length === 10'),
                 what='all user scripts to have run')
        self.is_(page.eval('typeof x'), 'undefined',
                 'Web page cannot see vars from USER_SCRIPT world')
        self.is_(page.eval('document.documentElement.dataset.r'), '12345_6789',
                 'All user scripts should share the same scope')
        self.browser.close_target(page)

        extension.unload()

    def test_03_worldId_validation(self):
        extension = self.start('@test_worldId_validation',
                               JS(r'''async function background() {
    const id = "single user script id";
    function testRegister(props) {
      // ^ Not async, so that callers can test the difference between sync vs
      // async errors from userScripts.register().
      return browser.userScripts.register([
        { id, includeGlobs: ["*"], js: [{ code: "// ..." }], ...props },
      ]);
    }
    async function doUnregister() {
      await browser.userScripts.unregister({ ids: [id] });
    }

    try {
      await browser.test.assertRejects(
        testRegister({ worldId: "_" }),
        "Invalid worldId: _",
        "worldId starting with underscore are reserved"
      );
      browser.test.log("worldId containing underscore after start is OK");
      await testRegister({ worldId: "x_" });
      await doUnregister();

      await browser.test.assertRejects(
        testRegister({ worldId: "x".repeat(257) }),
        /^Invalid worldId: x{257}$/,
        "Too long worldId is rejected"
      );
      browser.test.log("worldId length of 256 characters is OK");
      await testRegister({ worldId: "x".repeat(256) });
      await doUnregister();
      browser.test.log("worldId length of 256 double-byte characters is OK");
      await testRegister({ worldId: "\u{1234}".repeat(256) });
      await doUnregister();
      // The above shows that we do not count by the number of bytes, but by
      // the JS string length. The following assertion shows that we do not
      // somehow count by the number of Unicode characters.
      await browser.test.assertRejects(
        testRegister({ worldId: "\u{1f00d}".repeat(256) }),
        /^Invalid worldId: \u{1f00d}{256}$/u,
        "worldId length of 256 multi-code unit characters is rejected."
      );

      browser.test.assertThrows(
        () => testRegister({ worldId: 123 }),
        /worldId/,
        "Non-string worldId is rejected."
      );

      // Now test that worldId cannot be used with world "MAIN".
      await browser.test.assertRejects(
        testRegister({ world: "MAIN", worldId: "i" }),
        "worldId cannot be used with MAIN world.",
        "Should not support worldId with MAIN world"
      );

      await browser.test.assertRejects(
        testRegister({ world: "MAIN", worldId: "i" }),
        "worldId cannot be used with MAIN world.",
        "Should not support worldId with MAIN world"
      );

      // And not even with update().
      await testRegister({ world: "MAIN" });
      await browser.test.assertRejects(
        browser.userScripts.update([{ id, worldId: "y" }]),
        "worldId cannot be used with MAIN world.",
        "Should not update worldId to non-default world for world MAIN"
      );
      browser.test.log("Updating worldId + world=USER_SCRIPT at once is OK");
      await browser.userScripts.update([
        { id, world: "USER_SCRIPT", worldId: "y" },
      ]);
      await browser.test.assertRejects(
        browser.userScripts.update([{ id, world: "MAIN" }]),
        "worldId cannot be used with MAIN world.",
        "Should not change world to MAIN when worldId is non-default worldId"
      );
      browser.test.log("Update can set world=MAIN and clear worldId at once");
      await browser.userScripts.update([{ id, world: "MAIN", worldId: "" }]);
      await doUnregister();
    } catch (e) {
      browser.test.fail(`Unexpected error: ${e}`);
    }
    browser.test.sendMessage("done");
  }'''), host_permissions=())
        extension.await_message('done')
        extension.unload()

    def test_04_default_and_many_non_default_worldIds(self):
        extension = self.start('@test_default_and_many_non_default_worldIds',
                               JS(r'''async function background() {
      const matches = ["*://example.com/dummy"];
      // Adds results to the document's data-res, which every world shares.
      const push = `var push = (...values) => {
        const data = document.documentElement.dataset;
        data.res = JSON.stringify([...JSON.parse(data.res ?? "[]"), ...values]);
      };`;
      let scripts = [
        {
          id: "default world (worldId not specified)",
          matches,
          js: [{ code: `var x = x ?? []; x.push(-3)` }],
          runAt: "document_start",
          world: "USER_SCRIPT",
          // worldId not specified = default world.
        },
        {
          id: "default world (worldId is empty string)",
          matches,
          js: [{ code: `var x = x ?? []; x.push(-2)` }],
          runAt: "document_start",
          world: "USER_SCRIPT",
          worldId: "", // worldId "" is the default world.
        },
        {
          id: "default world (worldId is null)",
          matches,
          js: [{ code: `var x = x ?? []; x.push(-1)` }],
          runAt: "document_start",
          world: "USER_SCRIPT",
          worldId: null, // worldId null defaults to default world.
        },
        {
          id: "default world (export result from previous scripts)",
          matches,
          js: [{ code: push }, { code: `push(...x)` }],
          runAt: "document_end", // Runs after document_start in default world.
          world: "USER_SCRIPT",
          // worldId not specified = default world.
        },
      ];
      // expected result is [-3, -2, -1] is from default world above.
      const expectedResults = [-3, -2, -1]; // plus 1...50 from loop below.
      for (let i = 1; i <= 50; ++i) {
        expectedResults.push(i);
        // The first script initializes "x" if not done so before, the second
        // script exports it to the main world.
        scripts.push({
          id: `user script ${i} at document_start`,
          matches,
          js: [{ code: `var x = x ?? ${i};` }],
          runAt: "document_start",
          world: "USER_SCRIPT",
          worldId: `worldId ${i}`,
        });
        scripts.push({
          id: `user script ${i} at document_end`,
          matches,
          // If worlds were unexpectedly shared, x would be from another script
          // and false would be added to res instead of the number i.
          js: [{ code: push }, { code: `push(x === ${i} && ${i})` }],
          runAt: "document_end",
          world: "USER_SCRIPT",
          worldId: `worldId ${i}`,
        });
      }
      // If the page loads very fast, it is possible for document_end scripts
      // to still be compiling and not having been executed yet. To ensure that
      // we only check the results after all scripts have run, schedule a
      // document_idle script that runs after everything else.
      scripts.push({
        id: "document_idle, runs after everything else",
        matches: ["*://example.com/dummy"],
        js: [{ code: `document.documentElement.dataset.allTestScriptsRan = true;` }],
        runAt: "document_idle",
      });
      await browser.userScripts.register(scripts);
      browser.test.sendMessage("registered_and_expected", expectedResults);
    }'''))
        expected = extension.await_message('registered_and_expected')

        page = self.open_tab('http://example.com/dummy')
        wait_for(lambda: page.eval('document.documentElement.dataset.allTestScriptsRan'),
                 what='all user scripts to have run')
        self.is_(json.loads(page.eval('document.documentElement.dataset.res')), expected,
                 'Every script should execute in the world specified by worldId')
        self.browser.close_target(page)

        extension.unload()
