"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_native_messaging_perf.js.

The add-on's code is Firefox's, as it is. The native application is registered
as in test_ext_native_messaging.py."""

from extension_test_utils import JS
from firefox.test_ext_native_messaging import ID, NativeMessagingBase

MAX_ROUND_TRIP_TIME_MS = 30
MAX_RETRIES = 5

BACKGROUND = JS(r'''function background() {
  browser.test.onMessage.addListener(msg => {
    if (msg != "run-tests") {
      return;
    }

    let port = browser.runtime.connectNative("echo");

    function next() {
      port.postMessage({
        Lorem: {
          ipsum: {
            dolor: [
              "sit amet",
              "consectetur adipiscing elit",
              "sed do eiusmod tempor incididunt ut labore et dolore magna aliqua.",
            ],
            "Ut enim": [
              "ad minim veniam",
              "quis nostrud exercitation ullamco",
              "laboris nisi ut aliquip ex ea commodo consequat.",
            ],
            Duis: [
              "aute irure dolor in reprehenderit in",
              "voluptate velit esse cillum dolore eu",
              "fugiat nulla pariatur.",
            ],
            Excepteur: [
              "sint occaecat cupidatat non proident",
              "sunt in culpa qui officia deserunt",
              "mollit anim id est laborum.",
            ],
          },
        },
      });
    }

    const COUNT = 1000;
    let now;
    function finish() {
      let roundTripTime = (Date.now() - now) / COUNT;

      port.disconnect();
      browser.test.sendMessage("result", roundTripTime);
    }

    let count = 0;
    port.onMessage.addListener(() => {
      if (count == 0) {
        // Skip the first round, since it includes the time it takes
        // the app to start up.
        now = Date.now();
      }

      if (count++ <= COUNT) {
        next();
      } else {
        finish();
      }
    });

    next();
  });
}''')


class NativeMessagingPerfTest(NativeMessagingBase):

    # This test verifies that NativeMessaging is reasonably fast.
    def test_01_round_trip_perf(self):
        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'browser_specific_settings': {'gecko': {'id': ID}},
                'permissions': ['nativeMessaging'],
            })

        extension.startup()

        for _ in range(MAX_RETRIES):
            extension.send_message('run-tests')
            round_trip_time = extension.await_message('result', timeout=120)
            if round_trip_time <= MAX_ROUND_TRIP_TIME_MS:
                break

        extension.unload()

        self.assertLessEqual(round_trip_time, MAX_ROUND_TRIP_TIME_MS)
