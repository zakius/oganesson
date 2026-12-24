"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_userScripts_mv3_injection.js.

The add-ons' code is Firefox's, but a script of the USER_SCRIPT world writes
its results to the document's data-results, since it has no wrappedJSObject
here (webextensions/README.md in dubna). The user turns on "Allow User
Scripts" first (head_userScripts.py).
"""

import json

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import html
from firefox.head_userScripts import grant_user_scripts
from harness import wait_for


class UserScriptsMv3InjectionTest(FirefoxTest):
    hosts = ('example.com', 'example.net')
    routes = {
        # User scripts at document_start define resultCollector before this
        # does.
        '/resultCollector': html('<script>globalThis.resultCollector ??= "NotRun";</script>'),
    }

    def load(self, extension_id, host_permissions, background, files=None):
        grant_user_scripts(self, extension_id)
        return self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': extension_id}},
                'manifest_version': 3,
                'optional_permissions': ['userScripts'],
                'host_permissions': host_permissions,
            },
            background=background, files=files)

    def collect_results(self, url='http://example.com/resultCollector'):
        page = self.open_tab(url)
        results = page.eval('resultCollector')
        self.browser.close_target(page)
        return results

    def test_01_userScript_runs_in_MAIN_world(self):
        extension = self.load(
            '@userScript_runs_in_MAIN_world', ['*://example.com/*'],
            JS(r'''async function background() {
      browser.test.onMessage.addListener(async msg => {
        browser.test.assertEq("revoke_permission", msg, "Expected msg");
        await browser.permissions.remove({ permissions: ["userScripts"] });
        browser.test.assertEq(undefined, browser.userScripts, "API gone");
        browser.test.sendMessage("revoke_permission:done");
      });
      await browser.userScripts.register([
        {
          id: "basic",
          matches: ["*://example.com/resultCollector"],
          js: [
            { code: "window.resultCollector ??= [];" },
            { code: "resultCollector.push('1.code');" },
            { code: "resultCollector.push('2.code');" },
            { file: "3.file.js" },
            { code: "resultCollector.push('4.code');" },
            { code: "resultCollector.push('5.code');" },
            { file: "6.file.js" },
          ],
          runAt: "document_start",
          world: "MAIN",
        },
      ]);
      browser.test.sendMessage("registered");
    }'''),
            files={
                '3.file.js': "resultCollector.push('3.file');",
                '6.file.js': "resultCollector.push('6.file');",
            })

        page_before_ext_started = self.open_tab('http://example.com/resultCollector')

        extension.startup()
        extension.await_message('registered')

        self.is_(self.collect_results(),
                 ['1.code', '2.code', '3.file', '4.code', '5.code', '6.file'],
                 'All MAIN world scripts executed in a new page after registration')
        self.is_(page_before_ext_started.eval('resultCollector'), 'NotRun',
                 'User scripts did not execute in content that existed before registration')
        self.browser.close_target(page_before_ext_started)

        # Verify that when the "userScripts" permission is revoked, that scripts
        # won't be injected in new documents.
        extension.send_message('revoke_permission')
        extension.await_message('revoke_permission:done')
        self.is_(self.collect_results(), 'NotRun',
                 'Should not execute after permission revocation')

        extension.unload()

    def test_02_userScript_require_host_permissions(self):
        extension = self.load(
            '@userScript_require_host_permissions', ['*://example.net/*'],
            JS(r'''async function background() {
      await browser.userScripts.register([
        {
          id: "basic",
          matches: ["*://*/resultCollector"],
          js: [
            {
              code: `window.resultCollector ??= [];
                     resultCollector.push(origin);`,
            },
          ],
          runAt: "document_start",
          world: "MAIN",
        },
        {
          // For extra coverage use includeGlobs without matches, since most
          // other tests do use "matches". The underlying userScripts-specific
          // matches+includeGlobs matching logic is extensively covered by
          // test_WebExtensionContentScript_isUserScript in
          // test_WebExtensionContentScript.js.
          id: "includeGlobs without matches",
          includeGlobs: ["*resultCollector"],
          js: [{ code: "resultCollector.push(origin)" }],
          runAt: "document_start",
          world: "MAIN",
        },
      ]);
      browser.test.sendMessage("registered");
    }'''))

        extension.startup()
        extension.await_message('registered')

        self.is_(self.collect_results('http://example.net/resultCollector'),
                 ['http://example.net', 'http://example.net'],
                 'Can execute with host permissions')
        self.is_(self.collect_results('http://example.com/resultCollector'), 'NotRun',
                 'Cannot execute without host permissions')

        extension.unload()

    def test_03_userScript_runs_in_USER_SCRIPT_world(self):
        extension = self.load(
            '@userScript_runs_in_USER_SCRIPT_world', ['*://example.com/*'],
            JS(r'''async function background() {
      async function register() {
        await browser.userScripts.register([
          {
            id: "userScripts ID (for register and update)",
            matches: ["*://example.com/resultCollector"],
            js: [
              { file: "1.file.js" },
              // 1.file.js defines the "resultCollector_push" function, and that
              // function should be available to the other scripts since they all
              // run in the same USER_SCRIPT world.
              { code: "resultCollector_push('2.code');" },
              { file: "3.file.js" },
              { code: "resultCollector_push('4.code');" },
            ],
            runAt: "document_start",
            world: "USER_SCRIPT",
          },
        ]);
      }
      async function update() {
        await browser.userScripts.update([
          {
            id: "userScripts ID (for register and update)",
            js: [
              { file: "1.file.js" },
              { code: "resultCollector_push('2.updated');" },
            ],
          },
        ]);
      }

      browser.test.onMessage.addListener(async msg => {
        browser.test.assertEq("update_userScripts", msg, "Expected msg");
        await update();
        browser.test.sendMessage("update_userScripts:done");
      });
      await register();
      browser.test.sendMessage("registered");
    }'''),
            files={
                '1.file.js': '''
        var results = [];
        var resultCollector_push = msg => {
          results.push(msg);
          document.documentElement.dataset.results = JSON.stringify(results);
        };
        resultCollector_push("1.file");
      ''',
                '3.file.js': "resultCollector_push('3.file');",
            })

        def results(page):
            # The world is not the page's: the page sees none of its variables.
            self.is_(page.eval('typeof resultCollector_push'), 'undefined',
                     "the page has nothing of the user script's world")
            return json.loads(page.eval('document.documentElement.dataset.results ?? "null"'))

        page_before_ext_started = self.open_tab('http://example.com/resultCollector')

        extension.startup()
        extension.await_message('registered')

        page_after_register = self.open_tab('http://example.com/resultCollector')
        self.is_(results(page_after_register), ['1.file', '2.code', '3.file', '4.code'],
                 'All USER_SCRIPT world scripts executed in a new page after registration')
        self.is_(results(page_before_ext_started), None,
                 'User scripts did not execute in content that existed before registration')

        # Now call userScripts.update() and check whether it injects.
        extension.send_message('update_userScripts')
        extension.await_message('update_userScripts:done')

        # Reload - this is a new load after the userScripts.update() call.
        page_after_register.eval('void (globalThis.old = true)')
        page_after_register.call('Page.reload')
        wait_for(lambda: page_after_register.eval(
            '!globalThis.old && document.readyState == "complete"'), what='the page to reload')
        self.is_(results(page_after_register), ['1.file', '2.updated'],
                 'userScripts.update() applies new scripts to new documents')
        self.is_(results(page_before_ext_started), None,
                 'userScripts.update() does not run code in existing documents')

        self.browser.close_target(page_after_register)
        self.browser.close_target(page_before_ext_started)

        extension.unload()
