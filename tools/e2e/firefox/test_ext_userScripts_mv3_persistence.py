"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_userScripts_mv3_persistence.js.

The add-ons' code is Firefox's. The user turns on "Allow User Scripts" first
(head_userScripts.py), so the add-on updates one with its ID, and
runtime.onInstalled has the reason "update". A restart is one of the browser.

What differs from Firefox's test:

- The errors are Chromium's.
- A script without a source (`js: []`) is an error in Chromium, so the script
  with default values has one.
- update() for a script whose register() hasn't ended fails in Chromium, so the
  test awaits the register() first.

Left out: every look into Gecko, which are the scripts of the content process
(lookupScriptsInChild()), the blob: URLs of a script's code, and the entries of
the database. Instead of the scripts of the content process, the test looks at
getScripts() after the restart.
"""

import uuid

from extension_test_utils import JS, FirefoxTest
from firefox.head_userScripts import grant_user_scripts, keep_for_restart, restart


class UserScriptsMv3PersistenceTest(FirefoxTest):

    def load_test_extension(self, background):
        gecko_id = '{' + str(uuid.uuid4()) + '}'
        grant_user_scripts(self, gecko_id)
        return self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': gecko_id}},
                'manifest_version': 3,
                'optional_permissions': ['userScripts'],
            },
            background=background,
            files={'file1.js': '', 'file2.js': ''})

    def scripts(self, extension):
        """The add-on's registered scripts, as its background sees them."""
        page = self.browser.extension_background(extension.id)
        try:
            return page.eval('browser.userScripts.getScripts()')
        finally:
            page.close()

    def restart(self, extension):
        keep_for_restart(self, extension)
        restart(self, extension)
        extension.wakeup_background()
        self.wait_reports(lambda: extension.ready, 'the background to load again')

    def test_01_register_and_restart(self):
        extension = self.load_test_extension(JS(r'''function background() {
      const scriptIn = {
        id: "test1",
        matches: ["https://example.com/*"],
        js: [{ file: "file1.js" }, { file: "file2.js" }],
      };
      const expectedScriptOut = {
        ...scriptIn,
        allFrames: false,
        excludeMatches: null,
        includeGlobs: null,
        excludeGlobs: null,
        runAt: "document_idle",
        // Notable call-out: All other content script APIs default to "ISOLATED"
        // as the default world. In the userScripts API, we want to default to
        // "USER_SCRIPT" when the world is not specified.
        world: "USER_SCRIPT",
        worldId: "",
      };
      browser.runtime.onInstalled.addListener(async ({ reason }) => {
        browser.test.assertEq("update", reason, "onInstalled reason");
        await browser.userScripts.register([scriptIn]);
        browser.test.assertDeepEq(
          [expectedScriptOut],
          await browser.userScripts.getScripts(),
          "getScripts() after register"
        );
        browser.test.sendMessage("onInstalled");
      });
      browser.test.onMessage.addListener(async msg => {
        browser.test.assertEq("testStillRegistered", msg, "Expected message");
        browser.test.assertDeepEq(
          [expectedScriptOut],
          await browser.userScripts.getScripts(),
          "getScripts() still finds scripts"
        );
        browser.test.sendMessage("testStillRegistered:done");
      });
    }'''))

        extension.startup()
        extension.await_message('onInstalled')

        self.restart(extension)

        # Verifying that the scripts are still registered after browser restart
        extension.send_message('testStillRegistered')
        extension.await_message('testStillRegistered:done')

        extension.unload()

    def test_02_register_and_update_all_values(self):
        extension = self.load_test_extension(JS(r'''function background() {
      const id = "userScript_id";
      const scriptDefaults = {
        id,
        allFrames: false,
        // Chromium takes no script without a source.
        js: [{ code: "// default" }],
        // matches or includeGlobs must be non-empty, we cannot use [] here.
        matches: ["https://example.com/*"],
        excludeMatches: [],
        includeGlobs: [],
        excludeGlobs: [],
        runAt: "document_idle",
        world: "USER_SCRIPT",
        worldId: "",
      };
      const scriptDefaultsOut = {
        ...scriptDefaults,
        // An input of [] is equivalent to omitted, which is returned as null.
        // Chrome does the same.
        excludeMatches: null,
        includeGlobs: null,
        excludeGlobs: null,
      };
      // Keep this object in sync with expectedScriptsInContent below.
      const scriptNonDefaults = {
        id,
        allFrames: true,
        js: [
          { code: "// Hello world!" },
          { file: "file1.js" },
          { code: "//".repeat(1000) },
        ],
        matches: ["https://example.org/path/*"],
        excludeMatches: ["*://*/excludeme"],
        includeGlobs: ["*"],
        excludeGlobs: ["*excludeme*"],
        runAt: "document_end",
        world: "MAIN",
        // We cannot test a non-default worldId, because worldId can only take
        // a non-empty string with world USER_SCRIPT. Test coverage for worldId
        // is in test_ext_userScripts_mv3_worlds.js, test_worldId_validation.
        worldId: "",
      };

      const nullUpdate = Object.fromEntries(
        Object.keys(scriptDefaults).map(k => [k, null])
      );

      async function testRegisterDefaults() {
        await browser.userScripts.register([scriptDefaults]);
        browser.test.assertDeepEq(
          [scriptDefaultsOut],
          await browser.userScripts.getScripts(),
          "getScripts() after register with near-default properties"
        );

        await browser.userScripts.update([{ id }]);
        browser.test.assertDeepEq(
          [scriptDefaultsOut],
          await browser.userScripts.getScripts(),
          "userScripts.update call without update should not change anything"
        );

        await browser.userScripts.update([{ ...nullUpdate, id }]);
        browser.test.assertDeepEq(
          [scriptDefaultsOut],
          await browser.userScripts.getScripts(),
          "userScripts.update with all fields null should not change anything"
        );

        await browser.userScripts.update([scriptNonDefaults]);
        browser.test.assertDeepEq(
          [scriptNonDefaults],
          await browser.userScripts.getScripts(),
          "userScripts.update can change every property to a non-default value"
        );

        await browser.userScripts.update([scriptDefaults]);
        browser.test.assertDeepEq(
          [scriptDefaultsOut],
          await browser.userScripts.getScripts(),
          "userScripts.update restores non-default values when not null"
        );
      }

      async function testRegisterNonDefaults() {
        await browser.userScripts.register([scriptNonDefaults]);
        browser.test.assertDeepEq(
          [scriptNonDefaults],
          await browser.userScripts.getScripts(),
          "getScripts() after register with non-default properties"
        );

        await browser.userScripts.update([{ id }]);
        browser.test.assertDeepEq(
          [scriptNonDefaults],
          await browser.userScripts.getScripts(),
          "userScripts.update call without update should not change anything"
        );

        await browser.userScripts.update([{ ...nullUpdate, id }]);
        browser.test.assertDeepEq(
          [scriptNonDefaults],
          await browser.userScripts.getScripts(),
          "userScripts.update with all fields null should not change anything"
        );

        await browser.userScripts.update([scriptDefaults]);
        browser.test.assertDeepEq(
          [scriptDefaultsOut],
          await browser.userScripts.getScripts(),
          "userScripts.update can change every property to a near-default value"
        );

        // Sanity check that we can register the original js/code again:
        await browser.userScripts.update([scriptNonDefaults]);
        browser.test.assertDeepEq(
          [scriptNonDefaults],
          await browser.userScripts.getScripts(),
          "userScripts.update can restore original non-default values"
        );
      }

      browser.runtime.onInstalled.addListener(async () => {
        await testRegisterDefaults();
        await browser.userScripts.unregister({ ids: [id] });
        await testRegisterNonDefaults();
        browser.test.sendMessage("start_done");
      });
    }'''))
        extension.startup()
        extension.await_message('start_done')

        expected = [{
            'id': 'userScript_id',
            'allFrames': True,
            'js': [{'code': '// Hello world!'}, {'file': 'file1.js'}, {'code': '//' * 1000}],
            'matches': ['https://example.org/path/*'],
            'excludeMatches': ['*://*/excludeme'],
            'includeGlobs': ['*'],
            'excludeGlobs': ['*excludeme*'],
            'runAt': 'document_end',
            'world': 'MAIN',
            'worldId': '',
        }]
        self.is_(self.scripts(extension), expected, 'Got initial script registration')

        self.restart(extension)
        self.is_(self.scripts(extension), expected, 'Got the scripts after the restart')

        extension.unload()

    def test_03_no_partial_registrations_on_error(self):
        extension = self.load_test_extension(JS(r'''async function background() {
    try {
      const scriptBase = {
        matches: ["https://example.com/*"],
        js: [{ code: "// original" }, { file: "file1.js" }],
      };
      // For extra coverage, verify that we can call these APIs without
      // awaiting the promise. They are not expected to interfere with each
      // other.
      let promiseDuplicateSameCall = browser.userScripts.register([
        { ...scriptBase, id: "valid:ignore_me_1" },
        { ...scriptBase, id: "duplic" },
        { ...scriptBase, id: "duplic" },
        { ...scriptBase, id: "valid:ignore_me_2" },
      ]);
      let promiseReservedId = browser.userScripts.register([
        { ...scriptBase, id: "valid:ignore_me_3" },
        { ...scriptBase, id: "_reserved" },
        { ...scriptBase, id: "valid:ignore_me_4" },
      ]);
      let promiseValidBefore = browser.userScripts.register([
        { ...scriptBase, id: "validBefore1" },
        { ...scriptBase, id: "validBefore2" },
      ]);
      let promiseDuplicateBefore = browser.userScripts.register([
        { ...scriptBase, id: "validBefore1" }, // duplicate
      ]);
      browser.test.assertEq(
        await promiseValidBefore,
        undefined,
        "userScripts.register() succeeded (validBefore1 + validBefore2)"
      );
      let promiseUpdateNonExistent = browser.userScripts.update([
        { id: "validBefore1", js: [{ code: "// ignore me 1" }] },
        { ...scriptBase, id: "non_existent" },
      ]);
      let promiseUpdateDuplicate = browser.userScripts.update([
        { id: "validBefore1", js: [{ code: "// ignore me 2" }] },
        { id: "validBefore2", js: [{ code: "// ignore me 3" }] },
        { id: "validBefore2", js: [{ code: "// ignore me 4" }] },
      ]);
      let promiseUpdateNoMatchesNorGlobs = browser.userScripts.update([
        { id: "validBefore1", js: [{ code: "// ignore me 5" }] },
        { id: "validBefore2", matches: [] }, // = matches + includeGlobs empty
      ]);

      await browser.test.assertRejects(
        promiseDuplicateSameCall,
        "Duplicate script ID 'duplic'",
        "userScripts.register() should reject two scripts with same id"
      );
      await browser.test.assertRejects(
        promiseReservedId,
        "Script's ID '_reserved' must not start with '_'",
        "userScripts.register() should reject script with reserved ID"
      );

      await browser.test.assertRejects(
        promiseDuplicateBefore,
        "Duplicate script ID 'validBefore1'",
        "userScripts.register() should fail for existing ID"
      );
      await browser.test.assertRejects(
        promiseUpdateNonExistent,
        /'non_existent' does not exist/,
        "userScripts.update() should fail for non-existing ID"
      );
      await browser.test.assertRejects(
        promiseUpdateDuplicate,
        "Duplicate script ID 'validBefore2'",
        "userScripts.update() should reject two scripts with same id"
      );
      await browser.test.assertRejects(
        promiseUpdateNoMatchesNorGlobs,
        /'validBefore2'.*matches/,
        "userScripts.update() should reject update resulting in no matches"
      );

      const summarize = ({ id, matches, js }) => ({ id, matches, js });
      browser.test.assertDeepEq(
        [
          { ...scriptBase, id: "validBefore1" },
          { ...scriptBase, id: "validBefore2" },
        ],
        (await browser.userScripts.getScripts()).map(summarize),
        "When failures happen, unrelated scripts should not register."
      );

      // To complement promiseUpdateNoMatchesNorGlobs, verify that we can
      // indeed set to an empty matches, when includeGlobs is set.
      await browser.userScripts.update([
        { id: "validBefore2", matches: [], includeGlobs: ["ht*"] },
      ]);
      browser.test.assertDeepEq(
        [
          {
            matches: null,
            js: scriptBase.js,
            id: "validBefore2",
            includeGlobs: ["ht*"],
          },
        ],
        Array.from(
          await browser.userScripts.getScripts({ ids: ["validBefore2"] }),
          s => ({ ...summarize(s), includeGlobs: s.includeGlobs })
        ),
        "userScripts.update() with empty matches is OK if includeGlobs is set."
      );

      await browser.userScripts.unregister({
        ids: ["not_existing_start", "validBefore2", "not_existing_end"],
      });

      browser.test.assertDeepEq(
        [{ ...scriptBase, id: "validBefore1" }],
        (await browser.userScripts.getScripts()).map(summarize),
        "unregister() with non-existing IDs is not an error."
      );
    } catch (e) {
      browser.test.fail(`Unexpected failure: ${e}`);
    }
    browser.test.sendMessage("done");
  }'''))
        extension.startup()
        extension.await_message('done')

        # No junk is left of the calls that failed.
        self.is_([script['id'] for script in self.scripts(extension)], ['validBefore1'],
                 'only one script is registered')

        extension.unload()
