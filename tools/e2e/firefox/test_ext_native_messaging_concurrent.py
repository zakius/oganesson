"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_native_messaging_concurrent.js.

The add-on's code is Firefox's, as it is. The native application is registered
as in test_ext_native_messaging.py."""

from extension_test_utils import JS
from firefox.test_ext_native_messaging import ID, NativeMessagingBase

BACKGROUND = JS(r'''async function background() {
  // Prior to bug 1979546 being fixed, the test got stuck on Windows at 16.
  // Let's verify that things run smoothly even if we launch "many" more,
  // e.g. 70 (arbitrarily chosen, higher than 64).
  const NUMBER_OF_CONCURRENT_NATIVE_MESSAGING_APPS = 70;

  const openPorts = [];
  const remainingMsgs = new Set();
  const firstMessagePromises = [];
  for (let i = 0; i < NUMBER_OF_CONCURRENT_NATIVE_MESSAGING_APPS; ++i) {
    const dummyMsg = `pingpong-${i}`;
    const port = browser.runtime.connectNative("echo");
    openPorts[i] = port;
    remainingMsgs.add(i);
    firstMessagePromises[i] = new Promise(resolve => {
      port.onMessage.addListener(msg => {
        browser.test.assertEq(dummyMsg, msg, `Echoed back message ${i}`);
        remainingMsgs.delete(i);
        browser.test.log(`Remaining: ${Array.from(remainingMsgs)}`);
        resolve();
      });
      port.onDisconnect.addListener(() => {
        if (remainingMsgs.delete(i)) {
          // If the program somehow exits before it responded, note the
          // failure and continue (do not stay stuck).
          browser.test.fail(`onDisconnect fired before onMessage: ${i}`);
          resolve();
        } else {
          // onDisconnect should not fire when we call port.disconnect()
          // below.
          browser.test.fail(`Unexpected port.onDisconnect: ${i}`);
        }
      });
    });
    port.postMessage(dummyMsg);
  }
  browser.test.log(`Awaiting replies to: ${Array.from(remainingMsgs)}`);
  await Promise.all(firstMessagePromises);

  browser.test.log("Now verifying sendNativeMessage behavior");
  browser.test.assertEq(
    await browser.runtime.sendNativeMessage("echo", "one_off_msg"),
    "one_off_msg",
    "sendNativeMessage can still roundtrip after so many connectNative"
  );
  for (const port of openPorts) {
    port.disconnect();
  }
  browser.test.sendMessage("done");
}''')


class NativeMessagingConcurrentTest(NativeMessagingBase):

    # Regression test for https://bugzilla.mozilla.org/show_bug.cgi?id=1979546
    def test_01_many_connectNative_calls(self):
        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'browser_specific_settings': {'gecko': {'id': ID}},
                'permissions': ['nativeMessaging'],
            })
        extension.startup()
        extension.await_message('done', timeout=120)
        # Waiting for all echo processes to have exit
        self.wait_for_subprocess_exit()
        extension.unload()
