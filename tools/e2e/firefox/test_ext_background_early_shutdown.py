"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_background_early_shutdown.js.

The add-ons' code is Firefox's, as it is, and so are their manifests. A
crash is crash_background(), and slow.css comes from a local server that sends
its body only when the test allows it. Firefox's `backgroundState` is here
whether the browser has the add-on's background page: crash_background() waits
until the crashed one is gone, and a page that runs again sends its message.
Management.emit("change-permissions") is a real permissions.request() from a
page of the add-on, which the user allows, after a permissions.remove() of
what an earlier one granted. `terminateBackground()` is quick with
EVENT_PAGE_ARGS.

Left out, as Gecko internals:
- test_unload_extension_before_background_page_startup and
  test_unload_extension_during_background_page_startup, which hold Firefox's
  delayed start of a background between two phases of its own startup.
- The tasks that set the pref disableRestartPersistentAfterCrash, which keeps
  a crashed persistent background stopped. It is off in Firefox, and the
  last test has the default.
- test_process_spawning_disabled_because_of_too_many_crashes and the end of
  test_background_restarted_after_crash, which set the prefs of Firefox's
  crash threshold, read its telemetry, and allow new processes again with a
  call of Firefox's own. This browser's limit is fixed (dubna's
  firefox_background_crash.cc).
"""

import threading
import time

from extension_test_utils import EVENT_PAGE_ARGS, JS, TEST_API_FILE, FirefoxTest

allow_stylesheet_to_load = threading.Event()


def slow_css(headers):
    def body():
        allow_stylesheet_to_load.wait(60)
        yield b'body { color: rgb(1, 2, 3); }'
    return 200, {'Cache-Control': 'no-cache', 'Content-Type': 'text/css'}, body()


class BackgroundEarlyShutdownTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)
    hosts = ('example.com',)
    routes = {'/slow.css': slow_css}

    def crash_while_starting_background(self, with_context):
        """do_test_crash_while_starting_background() with an event page."""
        allow_stylesheet_to_load.clear()
        self.server.requests.clear()
        self.addCleanup(allow_stylesheet_to_load.set)
        extension = self.load_extension(
            manifest={
                'background': {
                    'page': 'background.html',
                    'persistent': False,
                },
            },
            files={
                'background.html': '''<!DOCTYPE html>
         <meta charset="utf-8">
         <script src="background-immediate.js"></script>

         <!-- Delays DOMContentLoaded - see registerSlowStyleSheet -->
         <link rel="stylesheet" href="http://example.com/slow.css">
         <script src="background-deferred.js" defer></script>
      ''',
                'background-immediate.js': r'''
        dump("background-immediate.js is executing as expected.\n");
        if (%s) {
          // Accessing the browser API triggers context creation.
          browser.test.sendMessage("background_started_to_load");
        }
      ''' % ('true' if with_context else 'false'),
                'background-deferred.js': JS(r'''() => {
        dump("background-deferred.js is UNEXPECTEDLY executing.\n");
        browser.test.fail("Background startup should have been interrupted");
      }'''),
            })
        # The background's load event waits for the stylesheet.
        extension.ready = True
        extension.startup()

        if with_context:
            extension.await_message('background_started_to_load')
        self.wait_reports(lambda: '/slow.css' in self.server.requests, 'the request for slow.css')

        extension.crash_background()

        # Now that the background is gone, the server can respond without the
        # possibility of triggering the execution of background-deferred.js
        allow_stylesheet_to_load.set()
        # A background that starts again asks for slow.css again.
        time.sleep(1)
        extension.unload()

        # Can't be 0 because the background has started to load.
        # Can't be 2 because we are loading the background only once.
        self.is_(self.server.requests.count('/slow.css'), 1,
                 'Expected exactly one request for slow.css from background page')

    def test_01_crash_while_starting_event_page_without_context(self):
        self.crash_while_starting_background(with_context=False)

    def test_02_crash_while_starting_event_page_with_context(self):
        self.crash_while_starting_background(with_context=True)

    def test_03_crash_after_event_page_startup(self):
        extension = self.load_extension(
            manifest={
                'background': {'persistent': False},
            },
            background=JS('''function background() {
      window.onload = () => {
        browser.test.sendMessage("background_has_fully_loaded");
      };
    }'''))
        extension.startup()

        extension.await_message('background_has_fully_loaded')

        extension.crash_background()

        extension.wakeup_background()
        extension.await_message('background_has_fully_loaded')
        extension.terminate_background()

        extension.unload()

    def test_04_crash_and_wakeup_via_persistent_listeners(self):
        extension = self.load_extension(
            manifest={
                'background': {'persistent': False},
                'optional_permissions': ['tabs'],
            },
            background=JS('''function background() {
      const domreadyPromise = new Promise(resolve => {
        window.addEventListener("load", resolve, { once: true });
      });
      browser.permissions.onAdded.addListener(() => {
        browser.test.log("permissions.onAdded has fired");
        // Wait for DOMContentLoaded to have fired before notifying the test.
        // This guarantees that backgroundState is "running" instead of
        // potentially "starting".
        domreadyPromise.then(() => {
          browser.test.sendMessage("event_fired");
        });
      });
    }'''))
        extension.startup()

        def trigger_event_in_event_page():
            # A new page each time: a crash takes the add-on's open pages too.
            page = self.open_tab(f'chrome-extension://{extension.id}/{TEST_API_FILE}')
            page.eval('chrome.permissions.remove({permissions: ["tabs"]})')
            page.eval('void chrome.permissions.request({permissions: ["tabs"]})')

            def fired():
                for button in self.browser.views('MdTextButton', Text='Allow'):
                    if button.visible:
                        self.browser.click_view(button)
                return any(message[0] == 'event_fired' for message in extension.messages)
            self.wait_reports(fired, 'the event to reach the event page')
            extension.await_message('event_fired')
            self.browser.close_target(page)

        # Check that the event is triggered while the background is running.
        trigger_event_in_event_page()

        # Now check that the event wakes up a crashed background.
        for _ in range(5):
            extension.crash_background()

            trigger_event_in_event_page()

        extension.unload()

    def test_05_background_restarted_after_crash(self):
        extension = self.load_extension(
            manifest={
                'background': {'persistent': True},
            },
            background=JS('''function background() {
        window.addEventListener(
          "load",
          () => {
            browser.test.sendMessage("persistentbg_started");
          },
          { once: true }
        );
    }'''))

        extension.startup()
        extension.await_message('persistentbg_started')

        # Testing that a crashed persistent background is restarted after a crash
        extension.crash_background()
        extension.await_message('persistentbg_started')

        extension.crash_background()
        extension.await_message('persistentbg_started')

        extension.unload()
