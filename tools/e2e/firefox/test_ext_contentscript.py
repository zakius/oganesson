"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript.js.

The add-ons' code is Firefox's, as it is. A second load of a page makes no
"cached script" here, as Firefox's own script cache does: the check of the
state at document_start is the same.
"""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import data_routes


class ContentScriptTest(FirefoxTest):
    routes = data_routes('file_sample.html', 'file_document_open.html')

    def setUp(self):
        super().setUp()
        self.base_url = self.server.url('/data', host='localhost')

    def test_contentscript_run_at(self):
        gecko = {'gecko': {'id': 'contentscript@tests.mozilla.org'}}
        matches = ['http://*/*/file_sample.html']
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': gecko,
                'content_scripts': [
                    {'matches': matches, 'js': ['content_script_start.js'], 'run_at': 'document_start'},
                    {'matches': matches, 'js': ['content_script_end.js'], 'run_at': 'document_end'},
                    {'matches': matches, 'js': ['content_script_idle.js'], 'run_at': 'document_idle'},
                    # Test default `run_at`.
                    {'matches': matches, 'js': ['content_script_idle.js']},
                    {'matches': matches, 'js': ['content_script.js'], 'run_at': 'document_idle'},
                ],
            },
            background=JS('''function background() {
    browser.runtime.onMessage.addListener(
      ([msg, expectedStates, readyState]) => {
        if (msg == "chrome-namespace-ok") {
          browser.test.sendMessage(msg);
          return;
        }

        browser.test.assertEq("script-run", msg, "message type is correct");
        browser.test.assertTrue(
          expectedStates.includes(readyState),
          `readyState "${readyState}" is one of [${expectedStates}]`
        );
        browser.test.sendMessage("script-run-" + expectedStates[0]);
      }
    );
  }'''),
            files={
                'content_script_start.js': JS('''function contentScriptStart() {
    browser.runtime.sendMessage([
      "script-run",
      ["loading"],
      document.readyState,
    ]);
  }'''),
                'content_script_end.js': JS('''function contentScriptEnd() {
    browser.runtime.sendMessage([
      "script-run",
      ["interactive", "complete"],
      document.readyState,
    ]);
  }'''),
                'content_script_idle.js': JS('''function contentScriptIdle() {
    browser.runtime.sendMessage([
      "script-run",
      ["complete"],
      document.readyState,
    ]);
  }'''),
                'content_script.js': JS('''function contentScript() {
    let manifest = browser.runtime.getManifest();
    void manifest.applications.gecko.id;
    browser.runtime.sendMessage(["chrome-namespace-ok"]);
  }'''),
            })

        ran = []
        for state in ('loading', 'interactive', 'complete'):
            extension.on_message(f'script-run-{state}', lambda state=state: ran.append(state))
        extension.startup()
        page = self.open_tab(f'{self.base_url}/file_sample.html')
        extension.await_message('chrome-namespace-ok')
        self.wait_reports(lambda: ran.count('complete') > 1, 'the document_idle scripts')
        self.browser.close_target(page)

        self.assertEqual(ran.count('loading'), 1, 'document_start script ran exactly once')
        self.assertEqual(ran.count('interactive'), 1, 'document_end script ran exactly once')
        self.assertEqual(ran.count('complete'), 2, 'document_idle script ran exactly twice')
        extension.unload()

    def test_contentscript_window_open(self):
        script = '''async () => {
    /* globals x */
    browser.test.assertEq(1, x, "Should only run once");

    if (top !== window) {
      // Wait for our parent page to load, then set a timeout to wait for the
      // document.open call, so we make sure to not tear down the extension
      // until after we've done the document.open.
      await new Promise(resolve => {
        top.addEventListener("load", () => setTimeout(resolve, 0), {
          once: true,
        });
      });
    }

    browser.test.sendMessage("content-script", [location.href, top === window]);
  }'''
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'contentscript@tests.mozilla.org'}},
                'content_scripts': [{
                    'matches': ['<all_urls>'],
                    'js': ['content_script.js'],
                    'run_at': 'document_start',
                    'match_about_blank': True,
                    'all_frames': True,
                }],
            },
            files={'content_script.js': f'var x = (x || 0) + 1;\n({script})();'})
        extension.startup()

        url = f'{self.base_url}/file_document_open.html'
        page = self.open_tab(url)
        found = extension.await_message('content-script')
        # Sometimes there is a script in the initial about:blank of the top
        # level frame, sometimes not. Either way is fine, as long as there
        # aren't two in the same document.open() document.
        if found[0] == 'about:blank':
            self.assertTrue(found[1])
            found = extension.await_message('content-script')
        self.assertEqual(found, [url, True])
        self.assertEqual(extension.await_message('content-script'), [url, False])
        self.browser.close_target(page)
        extension.unload()

    def test_cached_contentscript_on_document_start(self):
        extension = self.load_extension(
            manifest={'content_scripts': [{
                'matches': ['http://localhost/*/file_document_open.html'],
                'js': ['content_script.js'],
                'run_at': 'document_start',
            }]},
            files={'content_script.js': '''
        browser.test.sendMessage("content-script-loaded", {
          url: window.location.href,
          documentReadyState: document.readyState,
        });
'''})
        extension.startup()

        url = f'{self.base_url}/file_document_open.html'
        page = self.open_tab(url)
        expected = {'url': url, 'documentReadyState': 'loading'}
        self.assertEqual(extension.await_message('content-script-loaded'), expected)
        self.load_url(page, url)
        self.assertEqual(extension.await_message('content-script-loaded'), expected)
        extension.unload()
        self.browser.close_target(page)
