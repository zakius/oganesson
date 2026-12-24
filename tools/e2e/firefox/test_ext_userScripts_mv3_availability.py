"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_userScripts_mv3_availability.js.

The add-ons' code is Firefox's. The user turns on "Allow User Scripts" first
for the add-ons that use the API (head_userScripts.py), without which
Chromium keeps browser.userScripts from an add-on that has the permission. The
prompt of permissions.request() is off in Firefox's test.

Left out:

- The lists of all keys of browser.userScripts, which has other members here
  than Firefox's lazy getters: the test looks for the functions of the two APIs.
- Firefox's warning for the userScripts permission in Manifest V2.
- What a debug build of Firefox shows a content script.
"""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import DUMMY
from firefox.head_userScripts import grant_user_scripts, load_user_scripts_extension

UNSUPPORTED = 'Reading manifest: Property "user_scripts" is unsupported in Manifest Version 3'
CONTENT_SCRIPTS = [{
    'run_at': 'document_end',
    'js': ['content_script.js'],
    'matches': ['*://example.com/dummy'],
}]


class UserScriptsMv3AvailabilityTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/dummy': DUMMY}

    def check_user_scripts_warning(self, extension):
        self.is_(self.browser.install_warnings(extension.id), [UNSUPPORTED],
                 'Got expected warning when user_scripts manifest key is used in MV3')

    # Test that manifest.user_scripts does not expose a userScripts API in MV3.
    def test_01_legacy_userScripts_unavailable_in_mv3(self):
        extension = self.load_extension(
            manifest={'manifest_version': 3, 'user_scripts': {}},
            background=JS(r'''function background() {
      browser.test.assertEq(
        undefined,
        browser.userScripts,
        "Legacy userScripts API unavailable in MV3"
      );
      browser.test.sendMessage("bg_done");
    }'''))
        extension.startup()
        extension.await_message('bg_done')
        self.check_user_scripts_warning(extension)
        extension.unload()

    # Test that manifest.user_scripts.api_script does not expose a userScripts API
    # in content scripts.
    def test_02_legacy_userScripts_unavailable_in_mv3_content_script(self):
        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
                'user_scripts': {'api_script': 'api_script.js'},
                'content_scripts': CONTENT_SCRIPTS,
            },
            files={
                'api_script.js': JS(r'''() => {
        browser.test.fail("Unexpected execution of api_script.js");
      }'''),
                'content_script.js': JS(r'''function () {
        browser.test.assertEq(
          undefined,
          browser.userScripts,
          "Legacy userScripts API unavailable in MV3 content script"
        );
        browser.test.sendMessage("content_script_done");
      }'''),
            })
        extension.startup()

        page = self.open_tab('http://example.com/dummy')
        extension.await_message('content_script_done')
        self.browser.close_target(page)
        self.check_user_scripts_warning(extension)

        extension.unload()

    # Tests that when the legacy user_scripts key is present and the userScripts
    # permission, that none of the MV3-specific functionality is exposed.
    def test_03_legacy_userScripts_plus_userScripts_permission_mv2(self):
        extension_id = '@legacy_userScripts_plus_userScripts_permission_mv2'
        grant_user_scripts(self, extension_id)
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': extension_id}},
                'manifest_version': 2,
                'permissions': ['*://example.com/*'],
                'optional_permissions': ['userScripts'],
                'user_scripts': {'api_script': 'api_script.js'},
                'content_scripts': CONTENT_SCRIPTS,
            },
            background=JS(r'''async function background() {
      browser.test.assertDeepEq(
        ["register"],
        ["register", "update", "getScripts", "execute", "configureWorld"].filter(
          name => browser.userScripts[name]
        ),
        "Only the legacy userScripts.register method is available in MV2"
      );
      try {
        let retval = await browser.userScripts.register({
          js: [{ file: "userscript.js" }],
          runAt: "document_end",
          matches: ["*://example.com/dummy"],
        });
        browser.test.assertEq(
          "function",
          typeof retval.unregister,
          "Legacy register() should return object with unregister() method"
        );
        browser.test.assertThrows(
          () => browser.userScripts.register([]),
          /register/,
          "Expected error when MV3 userScripts API signature is called"
        );
      } catch (e) {
        browser.test.fail(`Unexpected error: ${e}`);
      }
      browser.test.sendMessage("bg_done");
    }'''),
            files={
                'api_script.js': JS(r'''() => {
        browser.userScripts.onBeforeScript.addListener(script => {
          script.defineGlobals({
            notifyUserScriptExecuted(typeofUserScripts) {
              browser.test.sendMessage("user_script_done", typeofUserScripts);
            },
          });
        });
        const userScriptsKeys = ["onBeforeScript", "getScripts", "execute"].filter(
          name => browser.userScripts?.[name]
        );
        browser.test.sendMessage("api_script_done", userScriptsKeys);
      }'''),
                'userscript.js': JS(r'''() => {
        // exported by api_script.js
        // eslint-disable-next-line no-undef
        notifyUserScriptExecuted(typeof globalThis?.browser?.userScripts);
      }'''),
                'content_script.js': JS(r'''function () {
        const userScriptsKeys = ["onBeforeScript", "getScripts", "execute"].filter(
          name => browser.userScripts?.[name]
        );
        browser.test.sendMessage("content_script_done", userScriptsKeys);
      }'''),
            })
        extension.startup()
        extension.await_message('bg_done')

        page = self.open_tab('http://example.com/dummy')
        self.is_(extension.await_message('api_script_done'), ['onBeforeScript'],
                 'Legacy api_script should only see legacy userScripts (not MV3) API')
        extension.await_message('content_script_done')
        self.is_(extension.await_message('user_script_done'), 'undefined',
                 'Legacy user script does never have access to browser.userScripts')
        self.browser.close_target(page)

        extension.unload()

    # Test that there are no traces of the legacy userScripts API in MV3, but only
    # the new userScripts API in MV3.
    def test_04_legacy_userScripts_plus_userScripts_permission_mv3(self):
        extension_id = '@legacy_userScripts_plus_userScripts_permission_mv3'
        grant_user_scripts(self, extension_id)
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': extension_id}},
                'manifest_version': 3,
                'optional_permissions': ['userScripts'],
                'host_permissions': ['*://example.com/*'],
                'user_scripts': {'api_script': 'api_script.js'},
                'content_scripts': CONTENT_SCRIPTS,
            },
            background=JS(r'''async function background() {
      browser.test.assertTrue(browser.userScripts, "userScripts API is in MV3");
      browser.test.assertEq(
        "function",
        typeof browser.userScripts.register,
        "userScripts.register should be defined in MV3"
      );
      browser.test.assertFalse(
        "onBeforeScript" in browser.userScripts,
        "Legacy userScripts.onBeforeScript is not exposed in MV3 extension"
      );
      browser.test.assertFalse(
        "UserScriptOptions" in browser.userScripts,
        "Legacy userScripts.UserScriptOptions is not exposed in MV3 extension"
      );

      browser.test.assertThrows(
        () => {
          browser.userScripts.register({
            js: [{ file: "userscript.js" }],
            runAt: "document_end",
            matches: ["*://example.com/dummy"],
          });
        },
        /register/,
        "Expected error when legacy userScripts API signature is called"
      );
      try {
        let retval = await browser.userScripts.register([]);
        browser.test.assertEq(
          undefined,
          retval,
          "userScripts.register() should NOT return an object from legacy API"
        );
      } catch (e) {
        browser.test.fail(`Unexpected error: ${e}`);
      }
      browser.test.sendMessage("bg_done");
    }'''),
            files={
                'api_script.js': JS(r'''() => {
        browser.test.fail("Unexpected execution of api_script.js");
      }'''),
                'userscript.js': JS(r'''() => {
        // User scripts cannot access extension APIs, so browser.test.fail()
        // cannot be called here. We just throw (which would result in a log
        // message instead of a hard failure). The implementation runs
        // api_script.js before userscript.js, so any unexpected execution is
        // expected to be caught by the api_script.js check.
        throw new Error("Unexpected execution of userscript.js");
      }'''),
                'content_script.js': JS('''function () {
        browser.test.sendMessage("content_script_done", typeof browser.userScripts);
      }'''),
            })
        extension.startup()
        extension.await_message('bg_done')

        page = self.open_tab('http://example.com/dummy')
        self.is_(extension.await_message('content_script_done'), 'undefined',
                 'MV3 content script should not see a userScripts namespace')
        self.browser.close_target(page)
        self.check_user_scripts_warning(extension)

        extension.unload()

    def test_05_enable_userScripts_via_permissions_request(self):
        extension = load_user_scripts_extension(self, {}, background=JS(r'''async function background() {
        const prom = new Promise(resolve => {
          browser.test.withHandlingUserInput(() => {
            resolve(browser.permissions.request({ permissions: ["userScripts"] }));
          });
        });
        browser.test.assertTrue(
          await prom,
          "permissions.request() can grant userScripts permission"
        );
        browser.test.assertTrue(browser.userScripts, "userScripts API granted");
        browser.test.sendMessage("done");
      }'''))
        extension.startup()
        extension.await_message('done')
        extension.unload()
