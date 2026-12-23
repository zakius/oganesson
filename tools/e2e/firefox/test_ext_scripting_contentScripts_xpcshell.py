"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_scripting_contentScripts.js.

The add-ons' code is Firefox's, as it is. createHttpServer() is the class's
server, at localhost as in Firefox.

Left out of the register and unregister tests: their last checks, which read
the extension.registeredContentScripts of Gecko's parent process. The add-ons
themselves check how many scripts are registered.
"""

from extension_test_utils import JS, FirefoxTest

HTML = {'Content-Type': 'text/html'}
FILE_SAMPLE = b"""<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
</head>
<body>

<div id="test">Sample text</div>

</body>
</html>
"""
FILE_SIMPLE_INLINE_SCRIPT = b"""<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
<title>file simple inline script</title>
</head>
<body>

<script>
"use strict";
// This file defines a global variable that tests can use to confirm that the
// script they are running is running in the context of the page.

var varInPage = "varInPage"; // eslint-disable-line no-unused-vars
</script>

</body>
</html>
"""


class ScriptingContentScriptsTest(FirefoxTest):
    routes = {
        '/data/file_sample.html': (200, HTML, FILE_SAMPLE),
        '/data/file_simple_inline_script.html': (200, HTML, FILE_SIMPLE_INLINE_SCRIPT),
    }

    def setUp(self):
        super().setUp()
        self.base_url = self.server.url('/data', host='localhost')

    def make_extension(self, manifest=None, **other_props):
        return self.load_extension(
            manifest={
                'manifest_version': 3,
                'permissions': ['scripting'],
                'host_permissions': ['http://localhost/*'],
                'granted_host_permissions': True,
                **(manifest or {}),
            },
            **other_props)

    def test_01_registerContentScripts_runAt(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      const TEST_CASES = [
        {
          title: "runAt: document_idle",
          params: [
            {
              id: "script-idle",
              js: ["script-idle.js"],
              matches: ["http://*/*/file_sample.html"],
              runAt: "document_idle",
              persistAcrossSessions: false,
            },
          ],
        },
        {
          title: "no runAt specified",
          params: [
            {
              id: "script-idle-default",
              js: ["script-idle-default.js"],
              matches: ["http://*/*/file_sample.html"],
              // `runAt` defaults to `document_idle`.
              persistAcrossSessions: false,
            },
          ],
        },
        {
          title: "runAt: document_end",
          params: [
            {
              id: "script-end",
              js: ["script-end.js"],
              matches: ["http://*/*/file_sample.html"],
              runAt: "document_end",
              persistAcrossSessions: false,
            },
          ],
        },
        {
          title: "runAt: document_start",
          params: [
            {
              id: "script-start",
              js: ["script-start.js"],
              matches: ["http://*/*/file_sample.html"],
              runAt: "document_start",
              persistAcrossSessions: false,
            },
          ],
        },
      ];

      let scripts = await browser.scripting.getRegisteredContentScripts();
      browser.test.assertEq(0, scripts.length, "expected no registered script");

      for (const { title, params } of TEST_CASES) {
        const res = await browser.scripting.registerContentScripts(params);
        browser.test.assertEq(undefined, res, `${title} - expected no result`);
      }

      scripts = await browser.scripting.getRegisteredContentScripts();
      browser.test.assertEq(
        TEST_CASES.length,
        scripts.length,
        `expected ${TEST_CASES.length} registered scripts`
      );
      browser.test.assertEq(
        JSON.stringify([
          {
            id: "script-idle",
            allFrames: false,
            matches: ["http://*/*/file_sample.html"],
            matchOriginAsFallback: false,
            runAt: "document_idle",
            world: "ISOLATED",
            persistAcrossSessions: false,
            cssOrigin: "author",
            js: ["script-idle.js"],
          },
          {
            id: "script-idle-default",
            allFrames: false,
            matches: ["http://*/*/file_sample.html"],
            matchOriginAsFallback: false,
            runAt: "document_idle",
            world: "ISOLATED",
            persistAcrossSessions: false,
            cssOrigin: "author",
            js: ["script-idle-default.js"],
          },
          {
            id: "script-end",
            allFrames: false,
            matches: ["http://*/*/file_sample.html"],
            matchOriginAsFallback: false,
            runAt: "document_end",
            world: "ISOLATED",
            persistAcrossSessions: false,
            cssOrigin: "author",
            js: ["script-end.js"],
          },
          {
            id: "script-start",
            allFrames: false,
            matches: ["http://*/*/file_sample.html"],
            matchOriginAsFallback: false,
            runAt: "document_start",
            world: "ISOLATED",
            persistAcrossSessions: false,
            cssOrigin: "author",
            js: ["script-start.js"],
          },
        ]),
        JSON.stringify(scripts),
        "got expected scripts"
      );

      browser.test.sendMessage("background-ready");
    }'''),
            files={
                'script-start.js': JS('''() => {
        browser.test.assertEq(
          "loading",
          document.readyState,
          "expected state 'loading' at document_start"
        );
        browser.test.sendMessage("script-ran", "script-start.js");
      }'''),
                'script-end.js': JS('''() => {
        browser.test.assertTrue(
          ["interactive", "complete"].includes(document.readyState),
          `expected state 'interactive' or 'complete' at document_end, got: ${document.readyState}`
        );
        browser.test.sendMessage("script-ran", "script-end.js");
      }'''),
                'script-idle.js': JS('''() => {
        browser.test.assertEq(
          "complete",
          document.readyState,
          "expected state 'complete' at document_idle"
        );
        browser.test.sendMessage("script-ran", "script-idle.js");
      }'''),
                'script-idle-default.js': JS('''() => {
        browser.test.assertEq(
          "complete",
          document.readyState,
          "expected state 'complete' at document_idle"
        );
        browser.test.sendMessage("script-ran", "script-idle-default.js");
      }'''),
            })

        scripts_ran = []
        extension.on_message('script-ran', scripts_ran.append)

        extension.startup()
        extension.await_message('background-ready')

        content_page = self.open_tab(f'{self.base_url}/file_sample.html')

        # The value below should be updated when TEST_CASES above is changed.
        self.wait_reports(lambda: len(scripts_ran) == 4, 'the content scripts')

        self.is_([
            'script-start.js',
            'script-end.js',
            'script-idle.js',
            'script-idle-default.js',
        ], scripts_ran, 'got expected executed scripts')

        self.browser.close_target(content_page)
        extension.unload()

    def test_02_registerContentScripts_world_MAIN(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      await browser.scripting.registerContentScripts([
        {
          id: "main-script-start",
          js: ["main_start.js"],
          matches: ["http://*/*/file_simple_inline_script.html"],
          runAt: "document_start",
          world: "MAIN",
          persistAcrossSessions: false,
        },
        {
          id: "main-script-end",
          js: ["main_end.js"],
          matches: ["http://*/*/file_simple_inline_script.html"],
          runAt: "document_end",
          world: "MAIN",
          persistAcrossSessions: false,
        },
      ]);

      let scripts = await browser.scripting.getRegisteredContentScripts();
      browser.test.assertEq("MAIN", scripts[0]?.world, "registered world:MAIN");

      browser.test.sendMessage("background-ready");
    }'''),
            files={
                'main_start.js': JS('''() => {
        // Sanity check: dynamically registered content script can run at
        // document_start, at which point varInPage should still be undefined.
        globalThis.varInPageAtDocumentStart = this.varInPage === "varInPage";
      }'''),
                'main_end.js': JS('''() => {
        // varInPage defined by file_simple_inline_script.html.
        globalThis.varInPageAtDocumentEnd = this.varInPage === "varInPage";
      }'''),
            })
        extension.startup()
        extension.await_message('background-ready')

        content_page = self.open_tab(f'{self.base_url}/file_simple_inline_script.html')
        result = content_page.eval('''({
            varInPageAtDocumentStart: globalThis.varInPageAtDocumentStart,
            varInPageAtDocumentEnd: globalThis.varInPageAtDocumentEnd,
        })''')
        self.is_(result, {'varInPageAtDocumentStart': False, 'varInPageAtDocumentEnd': True}, 'Expected MAIN world script to run')
        self.browser.close_target(content_page)
        extension.unload()

    def test_03_register_and_unregister(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      const script = {
        id: "a-script",
        js: ["script.js"],
        matches: ["http://*/*/file_sample.html"],
        persistAcrossSessions: false,
      };

      let results = await Promise.allSettled([
        browser.scripting.registerContentScripts([script]),
        browser.scripting.unregisterContentScripts(),
      ]);

      browser.test.assertEq(
        2,
        results.filter(result => result.status === "fulfilled").length,
        "got expected number of fulfilled promises"
      );

      let scripts = await browser.scripting.getRegisteredContentScripts();
      browser.test.assertEq(0, scripts.length, "expected no registered script");

      browser.test.sendMessage("background-done");
    }'''),
            files={'script.js': ''})

        extension.startup()
        extension.await_message('background-done')

        extension.unload()

    def test_04_register_and_unregister_multiple_times(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      // We use the same script `id` on purpose in this test.
      let results = await Promise.allSettled([
        browser.scripting.registerContentScripts([
          {
            id: "a-script",
            js: ["script-1.js"],
            matches: ["http://*/*/file_sample.html"],
            persistAcrossSessions: false,
          },
        ]),
        browser.scripting.unregisterContentScripts(),
        browser.scripting.registerContentScripts([
          {
            id: "a-script",
            js: ["script-2.js"],
            matches: ["http://*/*/file_sample.html"],
            persistAcrossSessions: false,
          },
        ]),
        browser.scripting.unregisterContentScripts(),
        browser.scripting.registerContentScripts([
          {
            id: "a-script",
            js: ["script-3.js"],
            matches: ["http://*/*/file_sample.html"],
            persistAcrossSessions: false,
          },
        ]),
      ]);

      browser.test.assertEq(
        5,
        results.filter(result => result.status === "fulfilled").length,
        "got expected number of fulfilled promises"
      );

      let scripts = await browser.scripting.getRegisteredContentScripts();
      browser.test.assertEq(1, scripts.length, "expected 1 registered script");

      browser.test.sendMessage("background-done");
    }'''),
            files={'script-1.js': '', 'script-2.js': '', 'script-3.js': ''})

        extension.startup()
        extension.await_message('background-done')

        extension.unload()

    def test_05_register_update_and_unregister(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      const script = {
        id: "a-script",
        js: ["script-1.js"],
        matches: ["http://*/*/file_sample.html"],
        persistAcrossSessions: false,
      };
      const updatedScript1 = { ...script, js: ["script-2.js"] };
      const updatedScript2 = { ...script, js: ["script-3.js"] };

      let results = await Promise.allSettled([
        browser.scripting.registerContentScripts([script]),
        browser.scripting.updateContentScripts([updatedScript1]),
        browser.scripting.updateContentScripts([updatedScript2]),
        browser.scripting.getRegisteredContentScripts(),
        browser.scripting.unregisterContentScripts(),
        browser.scripting.updateContentScripts([script]),
      ]);

      browser.test.assertEq(6, results.length, "expected 6 results");
      browser.test.assertEq(
        "fulfilled",
        results[0].status,
        "expected fulfilled promise (registeredContentScripts)"
      );
      browser.test.assertEq(
        "fulfilled",
        results[1].status,
        "expected fulfilled promise (updateContentScripts)"
      );
      browser.test.assertEq(
        "fulfilled",
        results[2].status,
        "expected fulfilled promise (updateContentScripts)"
      );
      browser.test.assertEq(
        "fulfilled",
        results[3].status,
        "expected fulfilled promise (getRegisteredContentScripts)"
      );
      browser.test.assertEq(
        JSON.stringify([
          {
            id: "a-script",
            allFrames: false,
            matches: ["http://*/*/file_sample.html"],
            matchOriginAsFallback: false,
            runAt: "document_idle",
            world: "ISOLATED",
            persistAcrossSessions: false,
            cssOrigin: "author",
            js: ["script-3.js"],
          },
        ]),
        JSON.stringify(results[3].value),
        "expected updated content script"
      );
      browser.test.assertEq(
        "fulfilled",
        results[4].status,
        "expected fulfilled promise (unregisterContentScripts)"
      );
      browser.test.assertEq(
        "rejected",
        results[5].status,
        "expected rejected promise because script should have been unregistered"
      );
      browser.test.assertEq(
        `Content script with id "${script.id}" does not exist.`,
        results[5].reason.message,
        "expected error message about script not found"
      );

      let scripts = await browser.scripting.getRegisteredContentScripts();
      browser.test.assertEq(0, scripts.length, "expected no registered script");

      browser.test.sendMessage("background-done");
    }'''),
            files={'script-1.js': '', 'script-2.js': '', 'script-3.js': ''})

        extension.startup()
        extension.await_message('background-done')

        extension.unload()

    # The following test case is a regression test for Bug 1851173.
    def test_06_contentScriptsAPI_vs_scriptingGetRegistered(self):
        extension = self.load_extension(
            manifest={'manifest_version': 2, 'permissions': ['scripting', '<all_urls>']},
            background=JS('''async function background() {
        await browser.contentScripts.register({
          runAt: "document_start",
          js: [{ file: "testcs.js" }],
          matches: ["<all_urls>"],
        });

        const scriptingScripts =
          await browser.scripting.getRegisteredContentScripts();
        browser.test.assertDeepEq(
          [],
          scriptingScripts,
          "Expect an empty array"
        );
        browser.test.sendMessage("background-done");
      }'''),
            files={'testcs.js': ''})

        extension.startup()
        extension.await_message('background-done')
        extension.unload()
