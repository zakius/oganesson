"""Ports of Firefox's two tests of the idle API:
toolkit/components/extensions/test/mochitest/test_ext_idle.html and
toolkit/components/extensions/test/xpcshell/test_ext_idle.js.

The add-ons' code is Firefox's, as it is. idleService.resetIdleTimeOut() is a
real key press, and "idle" is a screen without input for 15 seconds, the
shortest time that the API takes. Firefox's mochitest makes it one second with
its internals.

Left out of test_ext_idle.js: the tasks that watch which observers the add-on
adds to a mock of Firefox's idle service, a Gecko internal. The mochitest
checks setDetectionInterval() and onStateChanged with real input.
"""

import time

from extension_test_utils import JS, FirefoxTest


class IdleTest(FirefoxTest):

    def reset_idle_to_active(self):
        """resetIdleToActive()."""
        self.browser.key('Shift_L')

    def query_state(self, source):
        extension = self.load_extension(
            background=JS(source),
            manifest={
                'permissions': ['idle'],
            })
        extension.startup()
        extension.await_finish('idle')
        extension.unload()

    def test_01_with_real_idle_service(self):
        extension = self.load_extension(
            background=JS('''async function background() {
    // The minimum detection interval accepted by idle.queryState() and
    // idle.setDetectionInterval() is 15 seconds.
    const MINIMUM_DETECTION_INTERVAL = 15;

    async function callResetIdleToActive() {
      return new Promise(resolve => {
        browser.test.onMessage.addListener(function listener(msg) {
          browser.test.assertEq("resetIdleToActiveDone", msg, "Expected msg");
          browser.test.onMessage.removeListener(listener);
          resolve();
        });
        browser.test.sendMessage("resetIdleToActive");
      });
    }

    await callResetIdleToActive();
    // We have just reset idle, so idle.queryState() should return "active".
    let status = await browser.idle.queryState(MINIMUM_DETECTION_INTERVAL);
    browser.test.assertEq("active", status, "Idle status is active");

    let counter = 0;
    let resetToActiveAttempts = 0;
    let seenIdle = false;
    let seenActive = false;
    browser.idle.onStateChanged.addListener(async function listener(newState) {
      const num = ++counter;
      // At the first event we expect active->idle, and then back and forth.
      const expectedState = num % 2 === 1 ? "idle" : "active";
      browser.test.assertEq(
        expectedState,
        newState,
        `state when idle.onStateChanged fires ${num}x`
      );

      // Note: although we pass MINIMUM_DETECTION_INTERVAL here, we lower its
      // value to SMALL_IDLE_DETECTION_INTERVAL_IN_SECONDS elsewhere, to make
      // sure that the test has a high chance of detecting idle.
      let state = await browser.idle.queryState(MINIMUM_DETECTION_INTERVAL);
      // idle->active can happen during dispatch if the user triggers input.
      // active->idle can happen if the test runs slow and the idle interval
      // has elapsed, especially because we simulate a very short interval.
      if (state !== expectedState) {
        browser.test.log(`Unexpected queryState at ${num}: ${state}`);
        if (expectedState === "active" && seenIdle && !seenActive) {
          // To avoid retrying forever, give up after a few attempts.
          // When we give up, the test will time out awaiting idle_to_active.
          // We don't expect to hit this situation more than a handful of times
          // but retry 20 times to fail fast (tests usually time out after 30
          // seconds of inactivity).
          const MAX_RETRY_RESET_TO_ACTIVE_ATTEMPTS = 20;
          if (++resetToActiveAttempts > MAX_RETRY_RESET_TO_ACTIVE_ATTEMPTS) {
            browser.test.fail("queryState() does not match onStateChanged");
            return;
          }
          browser.test.log(`Retry attempt ${resetToActiveAttempts}`);
          // Trigger idle -> active transition to retry the check.
          callResetIdleToActive();
        }
        // If expecting "idle", just wait a little bit. Eventually enough time
        // has elapsed to trigger the idle state.
        return;
      }

      browser.test.assertEq(expectedState, state, `queryState at ${num}`);

      if (!seenIdle && newState === "idle") {
        seenIdle = true;
        browser.test.sendMessage("active_to_idle");
        return;
      }

      if (seenIdle && !seenActive && newState === "active") {
        seenActive = true;
        browser.idle.onStateChanged.removeListener(listener);
        browser.test.sendMessage("idle_to_active");
      }
    });

    // The default detection interval is 60 seconds. Lower it to the minimum.
    await browser.idle.setDetectionInterval(MINIMUM_DETECTION_INTERVAL);

    browser.test.sendMessage("listenerAdded");
  }'''),
            manifest={
                'permissions': ['idle'],
            })

        def reset(*_):
            self.reset_idle_to_active()
            extension.send_message('resetIdleToActiveDone')
        extension.on_message('resetIdleToActive', reset)

        extension.startup()

        extension.await_message('listenerAdded')

        # Waiting for active-to-idle transition
        extension.await_message('active_to_idle', timeout=60)

        self.reset_idle_to_active()

        # Waiting for idle-to-active transition
        extension.await_message('idle_to_active')
        extension.unload()

    def test_02_query_state_active(self):
        self.reset_idle_to_active()
        self.query_state('''function background() {
    browser.idle.queryState(20).then(
      status => {
        browser.test.assertEq("active", status, "Idle status is active");
        browser.test.notifyPass("idle");
      },
      err => {
        browser.test.fail(`Error: ${err} :: ${err.stack}`);
        browser.test.notifyFail("idle");
      }
    );
  }''')

    def test_03_query_state_idle(self):
        self.reset_idle_to_active()
        time.sleep(17)
        self.query_state('''function background() {
    browser.idle.queryState(15).then(
      status => {
        browser.test.assertEq("idle", status, "Idle status is idle");
        browser.test.notifyPass("idle");
      },
      err => {
        browser.test.fail(`Error: ${err} :: ${err.stack}`);
        browser.test.notifyFail("idle");
      }
    );
  }''')
