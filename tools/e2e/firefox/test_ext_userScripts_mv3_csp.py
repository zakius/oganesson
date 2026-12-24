"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_userScripts_mv3_csp.js.

The add-on's code is Firefox's, but a user script has no wrappedJSObject here
(webextensions/README.md in dubna), so it writes its result to the document's
data attributes. The user turns on "Allow User Scripts" first
(head_userScripts.py).

getWorldConfigurations() gives the worlds sorted by their IDs here, and in the
order of their configuration in Firefox: the test sorts them. The restart is
one of the browser.
"""

import json
import uuid

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import DUMMY
from firefox.head_userScripts import allow_user_scripts, keep_for_restart, restart
from harness import wait_for


class UserScriptsMv3CspTest(FirefoxTest):
    hosts = ('example.com', 'example.net')
    routes = {'/evalChecker': DUMMY}

    def check_eval(self, eval_ok, eval_blocked, message):
        """testEvalCheckerWithUserScripts(): in which worlds eval() runs."""
        page = self.open_tab('http://example.com/evalChecker')
        wait_for(lambda: page.eval('document.documentElement.dataset.done'),
                 what='the user scripts to run')
        data = page.eval('({...document.documentElement.dataset})')
        self.browser.close_target(page)
        self.is_([sorted(json.loads(data.get(name, '[]'))) for name in ('evalOk', 'evalBlocked')],
                 [eval_ok, eval_blocked], message)

    def start_eval_tester_extension(self):
        gecko_id = '{' + str(uuid.uuid4()) + '}'
        allow_user_scripts(self, gecko_id)
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': gecko_id}},
                'manifest_version': 3,
                'optional_permissions': ['userScripts'],
                'host_permissions': ['*://example.com/*'],
            },
            background=JS(r'''function background() {
      // This function will be serialized and executed as a user script.
      function testEvalInWorld(worldId) {
        // Adds the world to the document's data-eval-ok or data-eval-blocked.
        const report = list => {
          const data = document.documentElement.dataset;
          data[list] = JSON.stringify([
            ...JSON.parse(data[list] ?? "[]"),
            worldId,
          ]);
        };
        try {
          // eslint-disable-next-line no-eval
          eval("// If blocked by CSP, then this will throw");
          report("evalOk");
        } catch {
          report("evalBlocked");
        }
      }
      browser.test.onMessage.addListener(async (msg, args) => {
        if (msg === "grantUserScriptsPermission") {
          await browser.permissions.request({ permissions: ["userScripts"] });
          // To allow testEvalCheckerWithUserScripts() to know for certain
          // whether the user scripts have executed, trigger a notification
          // after all other user scripts have run.
          await browser.userScripts.register([
            {
              id: "evalChecker_done_marker",
              matches: ["*://example.com/evalChecker"],
              js: [{ code: "document.documentElement.dataset.done = true;" }],
              // document_idle is guaranteed to run after document_end above.
              runAt: "document_idle",
              world: "MAIN",
            },
          ]);
        } else if (msg === "registerUserScriptForWorldId") {
          const worldId = args;
          await browser.userScripts.register([
            {
              id: `script for world ${worldId}.`,
              matches: ["*://example.com/evalChecker"],
              js: [{ code: `(${testEvalInWorld})("${worldId}")` }],
              runAt: "document_end",
              worldId: worldId,
            },
          ]);
        } else if (msg === "configureWorld") {
          await browser.userScripts.configureWorld(args);
        } else if (msg === "resetWorldConfiguration") {
          await browser.userScripts.resetWorldConfiguration(args);
        } else if (msg === "getWorldConfigurations") {
          let res = await browser.userScripts.getWorldConfigurations();
          for (let properties of res) {
            // We are only interested in the worldId / csp properties, so drop
            // all other properties so we can keep the assertions simple.
            delete properties.messaging;
          }
          browser.test.sendMessage("getWorldConfigurations:done", res);
          return;
        } else {
          browser.test.fail(`Unexpected message: ${msg}`);
        }
        browser.test.sendMessage(`${msg}:done`);
      });
    }'''))
        extension.startup()
        self.send_message_with_user_input(
            extension, 'grantUserScriptsPermission:done', 'grantUserScriptsPermission')
        return extension

    def query(self, extension, message, *args):
        extension.send_message(message, *args)
        return extension.await_message(f'{message}:done')

    def check_worlds(self, extension, expected, message):
        worlds = self.query(extension, 'getWorldConfigurations')
        self.is_(sorted(worlds, key=lambda world: world['worldId']), expected, message)

    def test_01_clear_csp_in_default_USER_SCRIPT_world(self):
        extension = self.start_eval_tester_extension()

        self.query(extension, 'configureWorld', {'csp': ''})
        self.query(extension, 'registerUserScriptForWorldId', '')
        self.query(extension, 'registerUserScriptForWorldId', 'otherWorld')

        self.check_eval(['', 'otherWorld'], [],
                        'With empty csp in configureWorld(), user scripts can call eval().')
        self.check_worlds(extension, [{'worldId': '', 'csp': ''}],
                          'getWorldConfigurations() returns current CSP configuration')

        extension.unload()

    def test_02_world_specific_csp_override(self):
        extension = self.start_eval_tester_extension()

        # Override default: instead of blocking eval(), permit eval():
        self.query(extension, 'configureWorld', {'worldId': 'world_1', 'csp': ''})
        self.query(extension, 'configureWorld', {
            'csp': "script-src 'none'",  # Stricter than the default, and blocks eval().
            'worldId': 'world_3',
        })
        for world in ('', 'world_1', 'world_2', 'world_3'):
            self.query(extension, 'registerUserScriptForWorldId', world)

        self.check_eval(['world_1'], ['', 'world_2', 'world_3'],
                        'Can override CSP for specific world without affecting default world')

        # Setting empty CSP by default, to allow eval().
        self.query(extension, 'configureWorld', {'worldId': '', 'csp': ''})
        self.check_eval(['', 'world_1', 'world_2'], ['world_3'],
                        'CSP empty by default, except world_3 that blocked it explicitly')

        # Resetting CSP of default world
        self.query(extension, 'resetWorldConfiguration', None)
        self.check_eval(['world_1'], ['', 'world_2', 'world_3'],
                        'Default (strict) CSP is applied by default, except where allowed (world_1)')

        # Sanity check: Which worlds do we have configured?
        self.check_worlds(extension, [
            {'worldId': 'world_1', 'csp': ''},
            {'worldId': 'world_3', 'csp': "script-src 'none'"},
        ], 'getWorldConfigurations() returns current CSP configurations')

        # Test that we can reset a non-default world.
        self.query(extension, 'resetWorldConfiguration', 'world_3')
        self.check_eval(['world_1'], ['', 'world_2', 'world_3'],
                        'world_3 now defaults to the default, which still blocks eval()')
        self.check_worlds(extension, [{'worldId': 'world_1', 'csp': ''}],
                          'getWorldConfigurations() returns only remaining configuration')

        # Test that when a world is configured and the CSP is omitted, that it
        # falls back to the default world.
        self.query(extension, 'configureWorld', {'worldId': 'world_2'})
        self.query(extension, 'configureWorld', {'worldId': 'world_3', 'csp': None})
        self.check_eval(['world_1'], ['', 'world_2', 'world_3'],
                        "world_2 and world_3 fall back to the default world's CSP")
        # Now relax the default world again.
        self.query(extension, 'configureWorld', {'worldId': '', 'csp': ''})
        # Verify that it just updated the default world's csp, and not all others
        # that would fall back to the default.
        self.check_worlds(extension, [
            {'worldId': '', 'csp': ''},
            {'worldId': 'world_1', 'csp': ''},
            {'worldId': 'world_2', 'csp': None},
            {'worldId': 'world_3', 'csp': None},
        ], 'getWorldConfigurations() returns null where csp was not explicitly set')
        self.check_eval(['', 'world_1', 'world_2', 'world_3'], [],
                        'world_2 and world_3 use the new (relaxed) default world CSP')

        # Now set the default world without explicit CSP. Should default to strict.
        self.query(extension, 'configureWorld', {'worldId': ''})
        self.check_eval(['world_1'], ['', 'world_2', 'world_3'],
                        'When default world does not have explicit csp, default CSP is strict')
        self.check_worlds(extension, [
            {'worldId': '', 'csp': None},
            {'worldId': 'world_1', 'csp': ''},
            {'worldId': 'world_2', 'csp': None},
            {'worldId': 'world_3', 'csp': None},
        ], 'getWorldConfigurations() returns null where csp was not explicitly set')

        extension.unload()

    def test_03_configuration_persists_across_restarts(self):
        extension = self.start_eval_tester_extension()

        for world in ('', 'world_1', 'world_2', 'world_3'):
            self.query(extension, 'registerUserScriptForWorldId', world)

        # Default world: use defaults (fall back to default strict CSP).
        self.query(extension, 'configureWorld', {})
        # Set and reset world_1, just to show that there is no lingering state.
        self.query(extension, 'configureWorld', {'worldId': 'world_1', 'csp': ''})
        self.query(extension, 'resetWorldConfiguration', 'world_1')
        # world_2: relax CSP.
        self.query(extension, 'configureWorld', {'worldId': 'world_2', 'csp': ''})
        # world_3: fall back to default, which ultimately falls back to strict CSP.
        self.query(extension, 'configureWorld', {'worldId': 'world_3', 'csp': None})

        keep_for_restart(self, extension)
        restart(self, extension)
        extension.wakeup_background()
        self.wait_reports(lambda: extension.ready, 'the background to load again')

        self.check_worlds(extension, [
            {'worldId': '', 'csp': None},
            {'worldId': 'world_2', 'csp': ''},
            {'worldId': 'world_3', 'csp': None},
        ], 'getWorldConfigurations() returns null where csp was not explicitly set')
        self.check_eval(['world_2'], ['', 'world_1', 'world_3'],
                        'World-specific CSP configurations persist across restarts')

        extension.unload()
