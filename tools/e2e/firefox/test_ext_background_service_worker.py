"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_background_service_worker.js.

The add-on's code is Firefox's, as it is, but for the test API's worker file,
which runs sw.js (extension_test_utils.generate_files()). `active` answers a
page of the add-on, as in Firefox. The restart of Firefox's AddonManager is a
real restart of the browser, and AddonManager's disable() and enable() are the
user's in chrome://extensions (head.set_enabled()).

Left out: the task test_fail_spawn_extension_worker_for_disabled_extension,
which starts the worker by attaching Gecko's worker debugger, and in the other
one the checks of Gecko's service worker manager (its registration objects and
its dump on disk). That the worker ends when the add-on is disabled is read
from the browser's DevTools targets.
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head
from harness import wait_for


class BackgroundServiceWorkerTest(FirefoxTest):

    def assert_lifecycle_events(self, extension, expected, message):
        page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        self.assertEqual(
            page.eval(str(JS('''async () => {
      const { active } = await this.content.navigator.serviceWorker.ready;
      const { port1, port2 } = new content.MessageChannel();

      return new Promise(resolve => {
        port1.onmessage = msg => resolve(msg.data.lifecycleEvents);
        active.postMessage("test", [port2]);
      });
    }''')).replace('this.content.', '').replace('content.', ''), gesture=False),
            expected, f'Got the expected lifecycle events on {message}')
        self.browser.close_target(page)

    def test_01_serviceworker_lifecycle_events(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'version': '1.0',
                'background': {
                    'service_worker': 'sw.js',
                },
                'browser_specific_settings': {'gecko': {'id': 'test-bg-sw@mochi.test'}},
            },
            files={
                'page.html': '<!DOCTYPE html><body></body>',
                'sw.js': '''
        dump('Background ServiceWorker - executed\\n');

        const lifecycleEvents = [];
        self.oninstall = () => {
          dump('Background ServiceWorker - oninstall\\n');
          lifecycleEvents.push("install");
        };
        self.onactivate = () => {
          dump('Background ServiceWorker - onactivate\\n');
          lifecycleEvents.push("activate");
        };
        self.onmessage = (evt) => {
          dump('Background ServiceWorker - onmessage\\n');
          evt.ports[0].postMessage({ lifecycleEvents });
          dump('Background ServiceWorker - postMessage\\n');
        };
      ''',
            })

        extension.startup()

        self.assert_lifecycle_events(extension, ['install', 'activate'],
                                     'initial worker registration')

        self.restart_browser()

        self.assert_lifecycle_events(extension, [], 'on previous registration loaded')

        head.set_enabled(self, extension, False)
        prefix = f'chrome-extension://{extension.id}/'
        wait_for(lambda: not any(t['url'].startswith(prefix) and t['type'] == 'service_worker'
                                 for t in self.browser.targets()),
                 what='the extension service worker to be terminated')

        head.set_enabled(self, extension, True)
        self.assert_lifecycle_events(extension, ['install', 'activate'],
                                     'on disabled addon re-enabled')

        extension.unload()
