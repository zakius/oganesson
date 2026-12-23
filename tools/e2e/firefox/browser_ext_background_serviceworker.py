"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_background_serviceworker.js.

The add-ons' code is Firefox's, as it is, but for the test API's worker file,
which runs sw.js (extension_test_utils.generate_files()). This browser runs
extension service workers and lets an add-on's page register one, as Firefox
does with its prefs extensions.backgroundServiceWorker.enabled and
extensions.serviceWorkerRegister.allowed on.

Left out: assert_background_serviceworker_pref_enabled and the half of the
first task with serviceWorkerRegister.allowed off, which test Firefox's
prefs; that the worker runs in Firefox's extension process; and Gecko's
service worker registrations. That the worker is there, and gone after the
add-on's unload, is read from the browser's DevTools targets.
"""

from extension_test_utils import JS, FirefoxTest
from harness import wait_for


class BackgroundServiceWorkerTest(FirefoxTest):

    def test_01_serviceWorker_register(self):
        extension = self.load_extension(
            files={
                'page.html': "<!DOCTYPE html><script src='page.js'></script>",
                'page.js': JS('''async function () {
        try {
          await navigator.serviceWorker.register("sw.js");
        } catch (err) {
          browser.test.fail(
            `Unexpected error on registering a service worker: ${err}`
          );
          throw err;
        } finally {
          browser.test.sendMessage("test-serviceworker-register-allowed");
        }
      }'''),
                'sw.js': '',
            })
        extension.startup()

        # Verify that an extension page can register a moz-extension url
        # as a service worker if enabled by the related pref.
        page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        extension.await_message('test-serviceworker-register-allowed')
        self.browser.close_target(page)

        extension.unload()

    def test_02_cache_api_allowed(self):
        # Verify that Cache API support for moz-extension url availability is
        # conditioned only by the extensions.backgroundServiceWorker.enabled pref.
        extension = self.load_extension(
            background=JS('''async function background() {
      try {
        let cache = await window.caches.open("test-cache-api");
        browser.test.assertTrue(
          await window.caches.has("test-cache-api"),
          "CacheStorage.has should resolve to true"
        );

        // Test that adding and requesting cached moz-extension urls
        // works as well.
        let url = browser.runtime.getURL("file.txt");
        await cache.add(url);
        const content = await cache.match(url).then(res => res.text());
        browser.test.assertEq(
          "file content",
          content,
          "Got the expected content from the cached moz-extension url"
        );

        // Test that deleting the cache storage works as expected.
        browser.test.assertTrue(
          await window.caches.delete("test-cache-api"),
          "Cache deleted successfully"
        );
        browser.test.assertTrue(
          !(await window.caches.has("test-cache-api")),
          "CacheStorage.has should resolve to false"
        );
      } catch (err) {
        browser.test.fail(`Unexpected error on using Cache API: ${err}`);
        throw err;
      } finally {
        browser.test.sendMessage("test-cache-api-allowed");
      }
    }'''),
            files={
                'file.txt': 'file content',
            })

        extension.startup()
        extension.await_message('test-cache-api-allowed')
        extension.unload()

    def workers(self, extension):
        """The add-on's service workers that run."""
        return [t for t in self.browser.targets() if t['type'] == 'service_worker'
                and t['url'].startswith(f'chrome-extension://{extension.id}/')]

    def service_worker(self, extension, expect_message_reply):
        """testServiceWorker()"""
        # Activate the background service worker by exchanging a message
        # with it.
        page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        reply = page.eval(str(JS('''async () => {
          const { active } = await content.navigator.serviceWorker.ready;
          const { port1, port2 } = new content.MessageChannel();

          return new Promise(resolve => {
            port1.onmessage = msg => resolve(msg.data);
            active.postMessage("test", [port2]);
          });
    }''')).replace('content.', ''), gesture=False)

        self.assertEqual(reply, expect_message_reply,
                         'Got the expected reply from the extension service worker')
        self.assertEqual(len(self.workers(extension)), 1, 'The worker should be running')
        self.browser.close_target(page)

    def load_test_extension(self, version):
        return self.load_extension(
            use_addon_manager='temporary',
            manifest={
                'version': version,
                'background': {
                    'service_worker': 'sw.js',
                },
                'browser_specific_settings': {'gecko': {'id': 'test-bg-sw@mochi.test'}},
            },
            files={
                'page.html': '<!DOCTYPE html><body></body>',
                'sw.js': r'''
    self.onmessage = msg => {
      dump("Background ServiceWorker - onmessage handler\n");
      msg.ports[0].postMessage("reply:sw-v%s");
      dump("Background ServiceWorker - postMessage\n");
    };
    dump("Background ServiceWorker - executed\n");
  ''' % version,
            })

    def test_03_background_serviceworker_with_no_ext_apis(self):
        extension_v1 = self.load_test_extension(version='1')
        extension_v1.startup()

        self.service_worker(extension_v1, 'reply:sw-v1')

        # Load a new version of the same addon and verify that the
        # expected worker script is being executed.
        extension_v2 = self.load_test_extension(version='2')
        extension_v2.startup()
        self.is_(extension_v2.id, extension_v1.id,
                 'The extension uuid did not change as expected')

        self.service_worker(extension_v2, 'reply:sw-v2')

        extension_v2.unload()
        extension_v1.unload()
        wait_for(lambda: not self.workers(extension_v2),
                 what='the service worker to be terminated')
