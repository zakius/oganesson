"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_scripting_updateContentScripts.js.

The add-ons' code is Firefox's, as it is. createHttpServer() is the class's
server, at localhost as in Firefox.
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


class ScriptingUpdateContentScriptsTest(FirefoxTest):
    routes = {
        '/data/file_sample.html': (200, HTML, FILE_SAMPLE),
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

    def test_01_scripting_updateContentScripts(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      const script = {
        id: "a-script",
        js: ["script-1.js"],
        matches: ["http://*/*/*.html"],
        persistAcrossSessions: false,
      };

      await browser.scripting.registerContentScripts([script]);
      await browser.scripting.updateContentScripts([
        {
          id: script.id,
          js: ["script-2.js"],
        },
      ]);
      let scripts = await browser.scripting.getRegisteredContentScripts();
      browser.test.assertEq(1, scripts.length, "expected 1 registered script");

      browser.test.sendMessage("background-ready");
    }'''),
            files={
                'script-1.js': JS('''() => {
        browser.test.fail("script-1 should not be executed");
      }'''),
                'script-2.js': JS('''() => {
        browser.test.sendMessage(
          `script-2 executed in ${location.pathname.split("/").pop()}`
        );
      }'''),
            })

        extension.startup()
        extension.await_message('background-ready')

        content_page = self.open_tab(f'{self.base_url}/file_sample.html')

        extension.await_message('script-2 executed in file_sample.html')

        extension.unload()
        self.browser.close_target(content_page)

    def test_02_scripting_updateContentScripts_non_default_values(self):
        extension = self.make_extension(
            background=JS('''async function background() {
        const script = {
          id: "a-script",
          allFrames: true,
          matches: ["http://*/*/*.html"],
          matchOriginAsFallback: true,
          runAt: "document_start",
          world: "MAIN",
          persistAcrossSessions: false,
          cssOrigin: "author",
          css: ["style.js"],
          excludeMatches: ["http://*/*/foobar.html"],
          js: ["script.js"],
        };

        await browser.scripting.registerContentScripts([script]);

        // This should not modify the previously registered script.
        await browser.scripting.updateContentScripts([{ id: script.id }]);

        let scripts = await browser.scripting.getRegisteredContentScripts();
        browser.test.assertEq(
          JSON.stringify([script]),
          JSON.stringify(scripts),
          "expected unmodified registered script"
        );

        browser.test.sendMessage("background-done");
      }'''),
            files={'script.js': '', 'style.css': ''})

        extension.startup()
        extension.await_message('background-done')
        extension.unload()
