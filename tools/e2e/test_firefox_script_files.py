"""Registration file paths in Firefox add-ons and Chrome extensions (dubna#480)."""

import json
import tempfile
from pathlib import Path

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import developer_private
from firefox.head_devtools import open_toolbox_for_tab
from firefox.head_userScripts import grant_user_scripts
from harness import BrowserTest, extension_id, wait_for


# The same file in this extension, at an absolute URL, and on another host.
# Distinguish schema errors from later rejections when reading the file.
REGISTER = r'''(async () => {
  const paths = ["probe.js", chrome.runtime.getURL("probe.js"),
                 "moz-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/probe.js"];
  const matches = ["http://example.com/*"];
  const results = {};
  async function check(name, register) {
    results[name] = [];
    for (const [i, file] of paths.entries()) {
      let promise;
      try {
        promise = register(file, name + i);
      } catch (e) {
        results[name].push(/must be a relative URL/.test(e.message) ? "relative" : e.message);
        continue;
      }
      try {
        await promise;
        results[name].push("accepted");
      } catch (e) {
        results[name].push("rejected");
      }
    }
  }
  if (chrome.runtime.getManifest().manifest_version === 2) {
    await check("content", file => chrome.contentScripts.register({matches, js: [{file}]}));
    await check("css", file => chrome.contentScripts.register({matches, css: [{file}]}));
    await check("legacy", file => chrome.userScripts.register({matches, js: [{file}]}));
  } else {
    await check("user", (file, id) => chrome.userScripts.register([{id, matches, js: [{file}]}]));
    await check("script", (file, id) =>
      chrome.scripting.registerContentScripts([{id, matches, js: [file]}]));
    await check("userUpdate", file => chrome.userScripts.update([{id: "user0", js: [{file}]}]));
    await check("cssUpdate", file =>
      chrome.scripting.updateContentScripts([{id: "script0", css: [file]}]));
  }
  return results;
})()'''


class FirefoxScriptFilesTest(FirefoxTest):
    def test_registration_paths(self):
        other = self.load_extension(files={'probe.js': 'void 0;'})
        other.startup()
        for version in (2, 3):
            manifest = {'manifest_version': version, 'host_permissions': ['http://example.com/*']}
            if version == 2:
                manifest['user_scripts'] = {}
            else:
                gecko_id = 'script-files@example.com'
                grant_user_scripts(self, gecko_id)
                manifest.update(browser_specific_settings={'gecko': {'id': gecko_id}},
                                permissions=['scripting'], optional_permissions=['userScripts'])
            extension = self.load_extension(manifest=manifest, files={
                'page.html': '<!DOCTYPE html>', 'probe.js': 'void 0;'})
            extension.startup()
            page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
            try:
                results = page.eval(REGISTER.replace('aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', other.id))
                for name, result in results.items():
                    with self.subTest(api=name):
                        self.assertEqual(result, ['accepted', 'relative', 'relative'])
            finally:
                self.browser.close_target(page)
                extension.unload()


class ChromeScriptFilesTest(BrowserTest):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        folder = Path(cls.temp.name)
        cls.extension = extension_id(folder)
        manifest = {'manifest_version': 3, 'version': '1', 'name': 'Script paths',
                    'permissions': ['scripting', 'userScripts'],
                    'host_permissions': ['http://example.com/*'], 'devtools_page': 'devtools.html'}
        (folder / 'manifest.json').write_text(json.dumps(manifest))
        (folder / 'probe.js').write_text('void 0;')
        for name in ('devtools.html', 'page.html'):
            (folder / name).write_text('<!DOCTYPE html>')
        cls.browser_args = (f'--load-extension={folder}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.temp.cleanup()

    def test_registration_paths(self):
        developer_private(self, 'updateExtensionConfiguration',
                          {'extensionId': self.extension, 'userScriptsAccess': True})
        page = self.browser.new_tab(f'chrome-extension://{self.extension}/page.html')
        try:
            wait_for(lambda: page.eval('!!chrome.userScripts'), what='chrome.userScripts')
            # Chrome registers a path before it knows whether the file exists.
            # An accepted registration says nothing about access to the file.
            self.assertEqual(page.eval(REGISTER), {
                'user': ['accepted', 'accepted', 'accepted'],
                'script': ['accepted', 'accepted', 'accepted'],
                'userUpdate': ['accepted', 'accepted', 'accepted'],
                'cssUpdate': ['accepted', 'accepted', 'accepted']})
        finally:
            self.browser.close_target(page)

    def test_panel_paths(self):
        tab = self.browser.new_tab('about:blank')
        toolbox = open_toolbox_for_tab(self, tab)
        try:
            page = self.browser.page(f'chrome-extension://{self.extension}/devtools.html')
            try:
                self.assertEqual(page.eval("""(async () => {
                  const paths = ['page.html', chrome.runtime.getURL('page.html'),
                                 'moz-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/page.html'];
                  return Promise.all(paths.map((path, i) =>
                    chrome.devtools.panels.create('Panel ' + i, '', path).then(
                      () => 'created', () => 'rejected')));
                })()"""), ['created', 'created', 'rejected'])
            finally:
                page.close()
        finally:
            toolbox.close()
            self.browser.close_target(tab)


class RegisteredBeforeTest(FirefoxTest):

    def test_many_scripts_after_a_restart(self):
        """An add-on's first call after a restart waits for the scripts that it
        registered before. So many take the browser longer to read than the
        add-on to start."""
        extension = self.load_extension(
            manifest={'manifest_version': 2, 'permissions': ['scripting']},
            use_addon_manager='permanent',
            background=JS('''async function background() {
              const {scripting} = browser;
              const scripts = await scripting.getRegisteredContentScripts();
              if (!scripts.length) {
                await scripting.registerContentScripts(Array.from({length: 4000}, (_, number) => ({
                  id: `script-${number}`, js: ["script.js"], matches: ["http://example.com/*"],
                })));
              }
              browser.test.sendMessage("registered", scripts.length);
            }'''),
            files={'script.js': ''})
        extension.startup()
        self.assertEqual(extension.await_message('registered'), 0)
        self.restart_from_profile()
        self.assertEqual(extension.await_message('registered'), 4000)
        extension.unload()
