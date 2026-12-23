"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_scripting_contentScripts_file.js.

The add-ons' code is Firefox's, as it is. Firefox's pref
extensions.webextensions.fileSchemeAccess.requireOptIn is off in its test, so
that the add-on may run in file: pages; an unpacked add-on, as the test's is
here, may too. Firefox's data/dummy_page.html is a file in the browser's test
folder here.
"""

from extension_test_utils import JS, FirefoxTest

DUMMY_PAGE = """<!DOCTYPE html>

<html>
<body>
<p>Page</p>
</body>
</html>
"""


class ScriptingContentScriptsFileTest(FirefoxTest):

    def make_extension(self, manifest=None, **other_props):
        return self.load_extension(
            manifest={
                'manifest_version': 3,
                'permissions': ['scripting'],
                'host_permissions': ['<all_urls>'],
                'granted_host_permissions': True,
                **(manifest or {}),
            },
            **other_props)

    def test_01_registered_content_script_with_files(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      const MATCHES = [
        { id: "script-1", matches: ["<all_urls>"] },
        { id: "script-2", matches: ["file:///*"] },
        { id: "script-3", matches: ["file://*/*dummy_page.html"] },
        { id: "fail-if-executed", matches: ["*://*/*"] },
      ];

      await browser.scripting.registerContentScripts(
        MATCHES.map(({ id, matches }) => ({
          id,
          js: [`${id}.js`],
          matches,
          persistAcrossSessions: false,
        }))
      );

      browser.test.sendMessage("background-ready");
    }'''),
            files={
                'script-1.js': JS('''() => {
        browser.test.sendMessage("script-1-ran");
      }'''),
                'script-2.js': JS('''() => {
        browser.test.sendMessage("script-2-ran");
      }'''),
                'script-3.js': JS('''() => {
        browser.test.sendMessage("script-3-ran");
      }'''),
                'fail-if-executed.js': JS('''() => {
        browser.test.fail("this script should not be executed");
      }'''),
            })

        extension.startup()
        extension.await_message('background-ready')

        dummy_page = self.browser.root / 'dummy_page.html'
        dummy_page.write_text(DUMMY_PAGE)
        content_page = self.open_tab(dummy_page.as_uri())

        extension.await_message('script-1-ran')
        extension.await_message('script-2-ran')
        extension.await_message('script-3-ran')

        self.browser.close_target(content_page)
        extension.unload()
