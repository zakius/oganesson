"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_eventpage_messaging.js.

The add-ons' code is Firefox's, as it is. Firefox's pref
extensions.background.idle.timeout of a second is EVENT_PAGE_ARGS here: an
idle event page gets runtime.onSuspend after 10 seconds, and stops 5 seconds
later unless something cancels the suspend. Firefox's content page
(ExtensionTestUtils.loadContentPage()) is a tab.

Firefox loads the add-on as at the browser's start (startupReason
APP_STARTUP, delayedStartup) and holds its event page back with Gecko's
startup promises (ExtensionTestCommon.resetStartupPromises(),
notifyEarlyStartup(), notifyLateStartup()) until the extension page has
loaded, so that the page's runtime.onSuspend listener is there before the
first suspend. Here the event page starts as the add-on loads, as it does on
Firefox's install: the port lets it stop (terminate_background()), opens the
page, and starts the event page again (wakeup_background()) where Firefox
lets the startup finish. Firefox's wait for the extension's
"shutdown-background-script" event is terminate_background(), which waits
for the event page to stop.
"""

from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest


class EventPageMessagingTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)

    def load_event_page_and_extension_page(self, background_script, extension_page_script):
        extension = self.load_extension(
            manifest={
                'background': {'persistent': False},
            },
            background=background_script,
            files={
                'page.html': '<!DOCTYPE html><script src="page.js"></script>',
                'page.js': extension_page_script,
            })
        extension.startup()
        # The event page waits for the extension page, as Firefox's delayed
        # startup holds it back.
        extension.terminate_background()

        # Start extension page first, so that it can register runtime.onSuspend
        # before there is any chance of encountering a suspended event page.
        content_page = self.open_tab(f'chrome-extension://{extension.id}/page.html')

        # Extension page loaded, permitting event page to start up.
        extension.wakeup_background()

        extension.await_message('FINAL_SUSPEND')
        # Received FINAL_SUSPEND, awaiting full event page shutdown.
        extension.terminate_background()
        self.browser.close_target(content_page)
        extension.unload()

    def test_01_runtime_onMessage_cancels_suspend(self):
        self.load_event_page_and_extension_page(
            background_script=JS('''function backgroundScript() {
              // This background script registers listeners without calling any other
              // extension API. This ensures that if the event page suspend is canceled,
              // that it was intentionally done by the listener, and not as a side
              // effect of an unrelated extension API call.
              browser.runtime.onMessage.addListener(msg => {
                return Promise.resolve(`bg_pong:${msg}`);
              });
            }'''),
            extension_page_script=JS('''function extensionPageScript() {
              let cancelCount = 0;
              browser.runtime.onSuspendCanceled.addListener(() => {
                browser.test.assertEq(1, ++cancelCount, "onSuspendCanceled 1x");
              });
              let suspendCount = 0;
              let firstSuspendTestCompleted = false;
              browser.runtime.onSuspend.addListener(async () => {
                // We expect 2x suspend: first one we cancel, second one is final.
                if (++suspendCount === 1) {
                  // First suspend attempt.
                  browser.test.assertEq(0, cancelCount, "Not suspended yet");
                  let res = await browser.runtime.sendMessage("ping");
                  browser.test.assertEq(1, cancelCount, "onMessage cancels suspend");
                  browser.test.assertEq("bg_pong:ping", res, "onMessage result");
                  firstSuspendTestCompleted = true;
                } else {
                  browser.test.assertTrue(firstSuspendTestCompleted, "First test done");
                  browser.test.assertEq(2, suspendCount, "Second onSuspend");
                  browser.test.sendMessage("FINAL_SUSPEND");
                }
              });
              browser.test.log("Waiting for background to be suspended");
            }'''))

    def test_02_runtime_onConnect_cancels_suspend(self):
        self.load_event_page_and_extension_page(
            background_script=JS('''function backgroundScript() {
              // This background script registers listeners without calling any other
              // extension API. This ensures that if the event page suspend is canceled,
              // that it was intentionally done by the listener, and not as a side
              // effect of an unrelated extension API call.
              browser.runtime.onConnect.addListener(() => {
                // Set by extensionPageScript before runtime.connect():
                globalThis.notify_extensionPage_got_onConnect();
              });
            }'''),
            extension_page_script=JS('''function extensionPageScript() {
              let cancelCount = 0;
              browser.runtime.onSuspendCanceled.addListener(() => {
                browser.test.assertEq(1, ++cancelCount, "onSuspendCanceled 1x");
              });
              let suspendCount = 0;
              let firstSuspendTestCompleted = false;
              let port; // Prevent port from being gc'd during test.
              browser.runtime.onSuspend.addListener(async () => {
                // We expect 2x suspend: first one we cancel, second one is final.
                if (++suspendCount === 1) {
                  // First suspend attempt.
                  browser.test.assertEq(0, cancelCount, "Not suspended yet");
                  // Call runtime.connect() twice:
                  // 1. First connect() should be triggering the reset.
                  // 2. We are immediately notified when runtime.onConnect is called.
                  // 2. We call connect() again to have another page->parent->background
                  //    roundtrip. This ensures that enough time to have been passed to
                  //    allow the first runtime.onConnect handling to have finished,
                  //    and to have triggeres onSuspendCanceled as desired.
                  for (let i = 0; i < 2; ++i) {
                    await new Promise(resolve => {
                      let bgGlobal = browser.extension.getBackgroundPage();
                      browser.test.assertTrue(!!bgGlobal, "Event page still running");
                      bgGlobal.notify_extensionPage_got_onConnect = resolve;
                      port = browser.runtime.connect({});
                    });
                  }
                  browser.test.assertEq(1, cancelCount, "onConnect cancels suspend");
                  firstSuspendTestCompleted = true;
                } else {
                  browser.test.assertTrue(firstSuspendTestCompleted, "First test done");
                  browser.test.assertEq(2, suspendCount, "Second onSuspend");
                  browser.test.assertEq(null, port.error, "port has no error");
                  browser.test.sendMessage("FINAL_SUSPEND");
                }
              });
              browser.test.log("Waiting for background to be suspended");
            }'''))

    def test_03_runtime_Port_onMessage_cancels_suspend(self):
        self.load_event_page_and_extension_page(
            background_script=JS('''function backgroundScript() {
              // This background script registers listeners without calling any other
              // extension API. This ensures that if the event page suspend is canceled,
              // that it was intentionally done by the listener, and not as a side
              // effect of an unrelated extension API call.
              browser.runtime.onConnect.addListener(port => {
                port.onMessage.addListener(() => {
                  // Set by extensionPageScript before runtime.connect():
                  globalThis.notify_extensionPage_got_port_onMessage();
                });
              });
            }'''),
            extension_page_script=JS('''function extensionPageScript() {
              let cancelCount = 0;
              browser.runtime.onSuspendCanceled.addListener(() => {
                browser.test.assertEq(1, ++cancelCount, "onSuspendCanceled 1x");
              });
              let suspendCount = 0;
              let firstSuspendTestCompleted = false;
              let port;
              browser.runtime.onSuspend.addListener(async () => {
                // We expect 2x suspend: first one we cancel, second one is final.
                if (++suspendCount === 1) {
                  // First suspend attempt.
                  browser.test.assertEq(0, cancelCount, "Not suspended yet");
                  browser.test.assertTrue(!!port, "Should run after we opened a port");
                  // Call port.postMessage() twice:
                  // 1. First port.postMessage() should be triggering the reset.
                  // 2. We are immediately notified when runtime.onMessage is called.
                  // 2. We postMessage() again to have another page->parent->background
                  //    roundtrip. This ensures that enough time to have been passed to
                  //    allow the first port.onMessage handling to have finished,
                  //    and to have triggeres onSuspendCanceled as desired.
                  for (let i = 0; i < 2; ++i) {
                    await new Promise(resolve => {
                      let bgGlobal = browser.extension.getBackgroundPage();
                      browser.test.assertTrue(!!bgGlobal, "Event page still running");
                      bgGlobal.notify_extensionPage_got_port_onMessage = resolve;
                      port.postMessage("");
                    });
                  }
                  browser.test.assertEq(
                    1,
                    cancelCount,
                    "port.onMessage cancels suspend"
                  );
                  firstSuspendTestCompleted = true;
                } else {
                  browser.test.assertTrue(firstSuspendTestCompleted, "First test done");
                  browser.test.assertEq(2, suspendCount, "Second onSuspend");
                  browser.test.sendMessage("FINAL_SUSPEND");
                }
              });
              browser.runtime.getBackgroundPage(bgGlobal => {
                browser.test.assertTrue(!!bgGlobal, "Event page has started");
                // Since the event page has started, this should trigger onConnect in
                // the event page. If somehow the event page has suspended in the
                // meantime, then we will detect that in runtime.onSuspend (and fail).
                port = browser.runtime.connect({});
                // Assuming that runtime.onConnect in the event page has received the
                // port and started listening, we should now wait for an attempt to
                // suspend the event page (and try to cancel that via port.onMessage).
                browser.test.log("Waiting for background to be suspended");
              });
            }'''))
