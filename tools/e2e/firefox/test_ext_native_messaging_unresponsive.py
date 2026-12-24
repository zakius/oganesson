"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_native_messaging_unresponsive.js.

The add-on's code is Firefox's, as it is. The native application is registered
as in test_ext_native_messaging.py."""

from extension_test_utils import JS
from firefox.test_ext_native_messaging import ID, NativeMessagingBase

WONTDIE_BODY = r'''
import signal
import struct
import sys
import time

signal.signal(signal.SIGTERM, signal.SIG_IGN)

stdin = getattr(sys.stdin, 'buffer', sys.stdin)
stdout = getattr(sys.stdout, 'buffer', sys.stdout)

def spin():
  while True:
    try:
      signal.pause()
    except AttributeError:
      time.sleep(5)

while True:
  rawlen = stdin.read(4)
  if len(rawlen) == 0:
    spin()

  msglen = struct.unpack('@I', rawlen)[0]
  msg = stdin.read(msglen)

  stdout.write(struct.pack('@I', msglen))
  stdout.write(msg)
'''

SCRIPTS = [
    ('wontdie', 'a native app that does not exit when stdin closes or on SIGTERM', WONTDIE_BODY,
     lambda path: {}),
]

BACKGROUND = JS(r'''function background() {
  let port = browser.runtime.connectNative("wontdie");

  const MSG = "echo me";
  // bounce a message to make sure the process actually starts
  port.onMessage.addListener(msg => {
    browser.test.assertEq(msg, MSG, "Received echoed message");
    browser.test.sendMessage("ready");
  });
  port.postMessage(MSG);
}''')


class NativeMessagingUnresponsiveTest(NativeMessagingBase):
    scripts = SCRIPTS

    # Test that an unresponsive native application still gets killed eventually
    def test_01_unresponsive_native_app(self):
        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'browser_specific_settings': {'gecko': {'id': ID}},
                'permissions': ['nativeMessaging'],
            })

        extension.startup()
        extension.await_message('ready')

        self.is_(len(self.native_apps()), 1, 'subprocess is running')

        extension.unload()
        self.wait_for_subprocess_exit()
