"""Firefox's toolkit/components/extensions/test/mochitest/test_ext_executeScript_mozextension.html.

The harness navigates using the real extension URL. The content script uses
runtime.getURL to embed the frames. A real toolbar click grants activeTab.
"""
from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest
from firefox.head_userScripts import load_user_scripts_extension

PAGE = 'https://example.com/?test=mozExtIframe'

BACKGROUND = JS(r'''function background() {
  function contentScript() {
    return `Executed successfully on ${window.location}`;
  }

  function tabsExecuteScript({ allFrames = false }) {
    return browser.tabs.executeScript({
      code: `(${contentScript})()`,
      allFrames,
    });
  }

  async function scriptingExecuteScript({ allFrames = false }) {
    const [tab] = await browser.tabs.query({ active: true });
    return browser.scripting.executeScript({
      target: { tabId: tab.id, allFrames },
      func: contentScript,
    });
  }

  async function userScriptsExecute({ allFrames = false }) {
    await new Promise(resolve => {
      browser.test.withHandlingUserInput(() => {
        resolve(
          browser.permissions.request({ permissions: ["userScripts"] })
        );
      });
    });
    const [tab] = await browser.tabs.query({ active: true });
    return browser.userScripts.execute({
      target: { tabId: tab.id, allFrames },
      js: [{ code: `(${contentScript})()` }],
    });
  }

  browser.test.onMessage.addListener(async (msg, opts = {}) => {
    const { assertion, activeTabPermission } = opts;
    const runTestCase = async () => {
      try {
        let res;
        switch (msg) {
          case "tabs.executeScript":
            res = await tabsExecuteScript(opts);
            break;
          case "scripting.executeScript":
            res = await scriptingExecuteScript(opts);
            delete res[0].documentId; // Test only cares about frameId.
            break;
          case "userScripts.execute":
            res = await userScriptsExecute(opts);
            delete res[0].documentId; // Test only cares about frameId.
            break;
          default:
            browser.test.fail(`Got unexpected test message: ${msg}`);
            browser.test.sendMessage(`${msg}:done`);
            return;
        }
        browser.test.assertDeepEq(
          assertion.expected,
          { success: res },
          assertion.message
        );
        browser.test.sendMessage(`${msg}:done`);
      } catch (err) {
        browser.test.assertDeepEq(
          assertion.expected,
          { error: `${err.message}` },
          assertion.message
        );
        browser.test.sendMessage(`${msg}:done`);
      }
    };
    if (activeTabPermission) {
      const actionAPI = browser.action ?? browser.browserAction;
      actionAPI.onClicked.addListener(async function runOnActionClicked() {
        actionAPI.onClicked.removeListener(runOnActionClicked);
        await runTestCase();
      });
      browser.test.sendMessage("bgpage:action-listener-registered");
    } else {
      await runTestCase();
    }
  });
  browser.test.sendMessage("bgpage:ready");
}''')

FRAMES = JS(r'''function () {
  // forward post message events
  // eslint-disable-next-line mozilla/balanced-listeners
  window.addEventListener("message", event => {
    browser.test.sendMessage(event.data);
  });
  const iframeExt = document.createElement("iframe");
  iframeExt.src = browser.runtime.getURL("extpage.html");
  const iframeExtSandboxed = document.createElement("iframe");
  iframeExtSandboxed.src = browser.runtime.getURL(
    "extpage-sandboxed.html"
  );
  iframeExtSandboxed.setAttribute("sandbox", "allow-scripts");
  document.body.append(iframeExtSandboxed, iframeExt);
}''')

REGISTER_V2 = JS(r'''function background() {
  browser.test.assertThrows(
    () =>
      browser.contentScripts.register({
        js: [{ file: "content-script.js" }],
        matches: ["moz-extension://*/*"],
      }),
    /Error processing matches\.0: Value "moz-extension:\/\/\*\/\*" must either/,
    "MV2 contentScripts.register should throw on invalid moz-extension:// matches"
  );
  browser.test.assertThrows(
    () =>
      browser.userScripts.register({
        js: [{ file: "content-script.js" }],
        matches: ["moz-extension://*/*"],
      }),
    /Error processing matches\.0: Value "moz-extension:\/\/\*\/\*" must either/,
    "MV2 userScripts.register should throw on invalid moz-extension:// matches"
  );
  browser.test.sendMessage("bgpage:test-done");
}''')

REGISTER_V3 = JS(r'''async function background() {
  await new Promise(resolve => {
    browser.test.withHandlingUserInput(() => {
      resolve(
        browser.permissions.request({ permissions: ["userScripts"] })
      );
    });
  });
  await browser.test.assertThrows(
    () =>
      browser.userScripts.register([
        {
          id: "",
          js: [{ file: "content-script.js" }],
          matches: ["moz-extension://*/*"],
        },
      ]),
    /Error processing 0\.matches\.0: Value "moz-extension:\/\/\*\/\*" must either/,
    "MV3 userScripts.register should throw on invalid moz-extension:// matches"
  );
  await browser.permissions.remove({ permissions: ["userScripts"] });
  browser.test.sendMessage("bgpage:test-done");
}''')

SCRIPTING = JS(r'''async function background() {
  await browser.scripting.registerContentScripts([
    {
      id: "test-mozextension-cs-matching",
      js: ["content-script.js"],
      // Registering the script to be executed on document start
      // so that by the time the extension page had been fully
      // loaded we expect the content script to have been already
      // detected and blocked.
      runAt: "document_start",
      matches: ["moz-extension://*/*"],
    },
  ]);
  browser.test.sendMessage(
    "bgpage:script-registered",
    browser.runtime.getURL("extpage.html")
  );
}''')


class ExecuteScriptMozExtensionTest(MochitestTest):
    def load(self, manifest, **props):
        if 'userScripts' in manifest.get('optional_permissions', []):
            return load_user_scripts_extension(self, manifest, **props)
        return self.load_extension(manifest=manifest, **props)

    def execute(self, version, *, active=False, sandbox=False, user=False):
        pages = ['extpage.html', 'extpage-sandboxed.html']
        manifest = {
            'manifest_version': version,
            'permissions': [] if user else ['scripting'],
            'content_scripts': [{'js': ['createSubFrame.js'], 'matches': [PAGE]}],
            'web_accessible_resources': pages if version == 2 else [
                {'resources': pages, 'matches': ['*://*/*']}],
        }
        if active:
            manifest['permissions'].append('activeTab')
            manifest['action' if version == 3 else 'browser_action'] = {}
        else:
            manifest['host_permissions'] = ['https://example.com/*']
        if sandbox:
            manifest['sandbox'] = {'pages': pages}
        if user:
            manifest['optional_permissions'] = ['userScripts']
        extension = self.load(manifest=manifest, background=BACKGROUND, files={
            'extpage.html': "<script src='extpage.js'></script>",
            'extpage.js': 'window.top.postMessage("extpage:ready", "*");',
            'extpage-sandboxed.html': "<script src='extpage-sandboxed.js'></script>",
            'extpage-sandboxed.js': 'window.top.postMessage("sandboxed-subframe:ready", "*");',
            'createSubFrame.js': FRAMES,
        })
        extension.startup()
        extension.await_message('bgpage:ready')
        methods = ['tabs.executeScript'] if version == 2 else []
        methods.append('userScripts.execute' if user else 'scripting.executeScript')
        for frames, url in [(False, f'chrome-extension://{extension.id}/extpage.html'), (True, PAGE)]:
            tab = self.open_tab(url)
            try:
                if frames:
                    extension.await_message('extpage:ready')
                    extension.await_message('sandboxed-subframe:ready')
                for method in methods:
                    expected = {'error': 'Missing host permission for the tab'}
                    if frames:
                        result = f'Executed successfully on {PAGE}'
                        expected = {'success': [result if method == 'tabs.executeScript' else
                                                {'frameId': 0, 'result': result}]}
                    extension.send_message(method, {
                        'activeTabPermission': active, 'allFrames': frames,
                        'assertion': {'expected': expected, 'message': f'{method} on {url}'},
                    })
                    if active:
                        extension.await_message('bgpage:action-listener-registered')
                        self.click_browser_action(extension, tab)
                    extension.await_message(method + ':done')
            finally:
                self.browser.close_target(tab)
        extension.unload()

    def test_contentScriptsAndUserScriptsRegister(self):
        for manifest, background in [
                ({'manifest_version': 2, 'user_scripts': {}}, REGISTER_V2),
                ({'manifest_version': 3, 'optional_permissions': ['userScripts']}, REGISTER_V3)]:
            extension = self.load(manifest=manifest, background=background,
                                            files={'content-script.js': 'void 0;'})
            extension.startup()
            extension.await_message('bgpage:test-done')
            extension.unload()

    def test_scriptingRegister(self):
        extension = self.load_extension(
            manifest={'permissions': ['scripting']}, background=SCRIPTING,
            files={'extpage.html': '<h1>TestExtPage</h1>',
                   # The harness only adds browser.test to manifest scripts.
                   # At document_start the root element may not exist yet.
                   'content-script.js': """
                     document.addEventListener("DOMContentLoaded", () => {
                       document.documentElement.dataset.injected = "yes";
                     });
                   """})
        extension.startup()
        url = extension.await_message('bgpage:script-registered')
        self.assertEqual(url, f'moz-extension://{extension.id}/extpage.html')
        page = self.open_tab(f'chrome-extension://{extension.id}/extpage.html')
        try:
            self.assertEqual(page.eval('document.querySelector("h1").textContent'), 'TestExtPage')
            self.assertFalse(page.eval('document.documentElement.hasAttribute("data-injected")'))
        finally:
            self.browser.close_target(page)
            extension.unload()

    def test_extension_patterns_on_web_pages(self):
        # Extra coverage for Chromium: an empty pattern set would match every
        # site. A second script must still run on its ordinary web match.
        extension = self.load_extension(
            manifest={'permissions': ['scripting', 'https://example.com/*']},
            background=JS(r"""async function background() {
              const own = browser.runtime.getURL("*");
              const web = "https://example.com/*";
              const scripts = [
                {id: "only", matches: ["moz-extension://*/*"], js: ["only.js"]},
                {id: "mixed", matches: [own, web], excludeMatches: [own], js: ["mixed.js"]},
              ];
              await browser.scripting.registerContentScripts(
                scripts.map(s => ({...s, runAt: "document_end"})));
              const registered = await browser.scripting.getRegisteredContentScripts();
              for (const script of scripts) {
                const found = registered.find(s => s.id === script.id);
                browser.test.assertDeepEq(script.matches, found.matches, "matches round trip");
                if (script.excludeMatches) {
                  browser.test.assertDeepEq(script.excludeMatches, found.excludeMatches,
                                            "excluded patterns round trip");
                }
              }
              browser.test.sendMessage("registered");
            }"""),
            files={'only.js': 'document.documentElement.dataset.only = "ran";',
                   'mixed.js': 'document.documentElement.dataset.mixed = "ran";'})
        extension.startup()
        extension.await_message('registered')
        page = self.open_tab(PAGE)
        try:
            self.assertEqual(page.eval('({...document.documentElement.dataset})'), {'mixed': 'ran'})
        finally:
            self.browser.close_target(page)
            extension.unload()

    def test_executeScript_manifestV2(self):
        self.execute(2)

    def test_executeScript_manifestV2_activeTabPermission(self):
        self.execute(2, active=True)

    def test_executeScript_manifestV3(self):
        self.execute(3)

    def test_executeScript_manifestV3_activeTabPermission(self):
        self.execute(3, active=True)

    def test_executeScript_manifestV3_userScripts(self):
        self.execute(3, user=True)

    def test_executeScript_manifestV3_userScripts_activeTabPermission(self):
        self.execute(3, user=True, active=True)

    def test_csp_sandbox_mv2_executeScript(self):
        self.execute(2, sandbox=True)

    def test_csp_sandbox_mv3_executeScript(self):
        self.execute(3, sandbox=True)

    def test_csp_sandbox_activeTab_mv2_executeScript(self):
        self.execute(2, sandbox=True, active=True)

    def test_csp_sandbox_activeTab_mv3_executeScript(self):
        self.execute(3, sandbox=True, active=True)

    def test_csp_sandbox_mv3_userScripts_execute(self):
        self.execute(3, sandbox=True, user=True)

    def test_csp_sandbox_activeTab_mv3_userScripts_execute(self):
        self.execute(3, sandbox=True, user=True, active=True)
