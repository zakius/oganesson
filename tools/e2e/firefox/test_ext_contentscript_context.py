"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_context.js.

The add-ons' code is Firefox's, as it is. Firefox's test looks at the content
script's context object inside ExtensionContent. The port keeps what an add-on
sees: the page that comes back from the back/forward cache still has its
content script, and a private window has none. Left out:
- test_contentscript_context_unload_while_in_bfcache: only that object.
- test_contentscript_context_valid_during_execution: that object too, which
  the content script reaches through window.wrappedJSObject (dubna#100).
"""

from extension_test_utils import JS, FirefoxTest
from firefox.head import close_window, open_private_window, window_of
from firefox.head_contentscript import DUMMY


class ContentScriptContextTest(FirefoxTest):
    # The bundled uBlock Origin restarts itself at first, which drops the pages
    # kept for Back.
    wait_ubo = True
    hosts = ('example.com', 'example.org')
    routes = {'/dummy': DUMMY}

    def test_contentscript_context(self):
        extension = self.load_extension(
            manifest={'content_scripts': [{
                'matches': ['http://example.com/dummy*'],
                'js': ['content_script.js'],
                'run_at': 'document_start',
            }]},
            files={'content_script.js': JS('''function contentScript() {
    browser.test.sendMessage("content-script-ready");

    window.addEventListener(
      "pagehide",
      () => {
        browser.test.sendMessage("content-script-hide");
      },
      true
    );
    window.addEventListener("pageshow", () => {
      browser.test.sendMessage("content-script-show");
    });
  }''')})
        extension.startup()
        ready = []
        extension.on_message('content-script-ready', lambda: ready.append(True))

        page = self.open_tab('http://example.com/dummy')
        extension.await_message('content-script-show')
        # Navigate so that the content page is hidden in the bfcache.
        self.load_url(page, 'http://example.org/dummy')
        extension.await_message('content-script-hide')
        # Navigate back so the content page is resurrected from the bfcache.
        page.back()
        extension.await_message('content-script-show')
        self.assertEqual(len(ready), 1, 'the same content script, from the bfcache')

        self.browser.close_target(page)
        extension.await_message('content-script-hide')
        extension.unload()

    def test_contentscript_context_incognito_not_allowed(self):
        extension = self.load_extension(
            manifest={
                'content_scripts': [{
                    'matches': ['http://example.com/dummy'],
                    'js': ['content_script.js'],
                    'run_at': 'document_start',
                }],
                'permissions': ['http://example.com/*'],
            },
            background=JS('''async function background() {
    await browser.contentScripts.register({
      js: [{ file: "registered_script.js" }],
      matches: ["http://example.com/dummy"],
      runAt: "document_start",
    });

    browser.test.sendMessage("background-ready");
  }'''),
            files={
                'content_script.js': JS('''() => {
        browser.test.notifyFail("content_script_loaded");
      }'''),
                'registered_script.js': JS('''() => {
        browser.test.notifyFail("registered_script_loaded");
      }'''),
            })
        extension.startup()
        extension.await_message('background-ready')

        page = open_private_window(self)
        self.watch(page)
        self.load_url(page, 'http://example.com/dummy')
        self.assertEqual(extension.content_script_contexts(page), [],
                         'Extension unable to use content_script in private browsing window')
        close_window(self, window_of(self, page))
        extension.unload()
