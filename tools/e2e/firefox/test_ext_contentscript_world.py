"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_world.js.

The scripts of the MAIN world are Firefox's. Changed:
- In two of the tests Firefox's content script reads what they leave in the page
  through window.wrappedJSObject. The test reads it in the page here.
- The error for a world that doesn't exist is Chromium's.
- An error's stack is V8's, and V8 has no error.fileName. The test checks that
  a MAIN world script's stack doesn't name the add-on or its file.
"""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import data_routes

PAGE = 'http://example.com/data/file_simple_inline_script.html'
MATCHES = ['*://*/data/file_simple_inline_script.html']


class ContentScriptWorldTest(FirefoxTest):
    hosts = ('example.com',)
    routes = data_routes('file_simple_inline_script.html')

    def run_scripts(self, content_scripts, files):
        """The add-on, and the page after its content scripts have run."""
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': MATCHES, **script} for script in content_scripts]},
            files=files)
        extension.startup()
        page = self.open_tab(PAGE)
        extension.await_message('done')
        return extension, page

    def test_invalid_world(self):
        # MAIN and ISOLATED are the only supported values. The userScripts API
        # may define userScripts.ExecutionWorld.USER_SCRIPT, but that should
        # not be permitted as a value in manifest.json.
        normalized = self.normalize_manifest({'content_scripts': [
            {'js': ['dummy.js'], 'matches': ['*://*/*'], 'world': 'USER_SCRIPT'}]})
        self.assertRegex(normalized['error'] or '', "content_scripts.*'world'.*USER_SCRIPT")

    def test_world_main(self):
        extension, page = self.run_scripts(
            [{'js': ['main.js'], 'run_at': 'document_end', 'world': 'MAIN'},
             {'js': ['isolated.js'], 'world': 'ISOLATED'}],
            {
                'main.js': JS('''() => {
        globalThis.varFromExt = "varFromExt";
        globalThis.varInPageReadByExt = window.varInPage;
        globalThis.thisIsGlobalThis = this === globalThis;
        globalThis.thisIsWindow = this === window;
        globalThis.browserIsUndefined = typeof browser == "undefined";
      }'''),
                'isolated.js': JS('''() => {
        // Sanity check that the isolated world is distinct from main world.
        browser.test.assertEq(
          undefined,
          window.varInPage,
          "varInPage not directly visible in contentscript in ISOLATED world"
        );
        browser.test.assertEq(
          "varInPage",
          window.wrappedJSObject.varInPage,
          "After waiving xrays content script can see varInPage from page"
        );

        // Verify that main.js has executed.
        browser.test.assertEq(
          "varFromExt",
          window.wrappedJSObject.varFromExt,
          "MAIN world script has executed"
        );
        browser.test.assertEq(
          "varInPage",
          window.wrappedJSObject.varInPageReadByExt,
          "MAIN world script ran after the page's own scripts by default"
        );

        // Verify some more state in the main script.
        browser.test.assertTrue(
          window.wrappedJSObject.thisIsGlobalThis,
          "this === globalThis in MAIN script"
        );
        browser.test.assertTrue(
          window.wrappedJSObject.thisIsWindow,
          "this === window in MAIN script"
        );
        browser.test.assertTrue(
          window.wrappedJSObject.browserIsUndefined,
          "extension APIs are not defined (browser is undefined)"
        );
        browser.test.sendMessage("done");
      }'''),
            })
        self.browser.close_target(page)
        extension.unload()

    def test_world_main_run_at_order(self):
        run_ats = ('document_idle', 'document_end', 'document_start')
        extension, page = self.run_scripts(
            [*({'js': [f'main_world_{run_at}.js'], 'run_at': run_at, 'world': 'MAIN'}
               for run_at in run_ats),
             {'js': ['isolated_report_results.js'], 'world': 'ISOLATED'}],
            {
                **{f'main_world_{run_at}.js': '''
      globalThis.main_world_content_scripts_observed_run_at ??= [];
      main_world_content_scripts_observed_run_at.push("${run_at}");

      globalThis.ext_has_seen_varInPage ??= {};
      globalThis.ext_has_seen_varInPage["${run_at}"] = globalThis.varInPage;
    '''.replace('${run_at}', run_at) for run_at in run_ats},
                'isolated_report_results.js': 'browser.test.sendMessage("done");',
            })
        self.assertEqual(page.eval('main_world_content_scripts_observed_run_at'),
                         ['document_start', 'document_end', 'document_idle'],
                         'main world script ran in the order given by run_at')
        self.assertEqual(page.eval('Object.entries(ext_has_seen_varInPage).map('
                                   '([run_at, value]) => [run_at, value ?? "undefined"])'),
                         [['document_start', 'undefined'], ['document_end', 'varInPage'],
                          ['document_idle', 'varInPage']],
                         'varInPage seen at the right time')
        self.browser.close_target(page)
        extension.unload()

    def test_anonymous_filename(self):
        extension, page = self.run_scripts(
            [{'js': ['file_leak_me.js'], 'run_at': 'document_end', 'world': 'MAIN'},
             {'js': ['file_leak_me.js'], 'world': 'ISOLATED'}],
            {'file_leak_me.js': JS('''function fileExtractFilename() {
        let {stack} = new Error();
        if (window.varInPage) {
          window.mainResult = stack;
        } else {
          // The content script runs in an execution environment isolated from
          // non-extension code, so it is safe to expose the actual script URL.
          const contentScriptUrl = browser.runtime.getURL("file_leak_me.js");
          browser.test.assertTrue(
            stack.includes(`fileExtractFilename (${contentScriptUrl}`),
            `world:ISOLATED content script may see the extension URL: ${stack}`
          );
          browser.test.sendMessage("done");
        }
      }''')})
        # Code running in the MAIN world is shared with the web page. To
        # minimize information leakage, the script sources are anonymous.
        stack = page.eval('mainResult')
        self.assertIn('fileExtractFilename', stack)
        for leak in ('chrome-extension', 'moz-extension', extension.id, 'file_leak_me'):
            self.assertNotIn(leak, stack, "world:MAIN script should not leak the extension's URL")
        self.browser.close_target(page)
        extension.unload()
