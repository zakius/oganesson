"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_unload_frame.js.

The add-ons' code is Firefox's, as it is. The frame that Firefox's test adds to
its content page is added to a tab's page.

Left out: testSendMessage_and_remove_window, which counts on Firefox's test
closing the page before the background's immediate reply arrives there."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_mochitest import HTML, PAGES

SEND_MESSAGE_BACKGROUND = r'''function sendMessage_background(delayedNotifyPass) {
  browser.runtime.onMessage.addListener((msg, sender, sendResponse) => {
    browser.test.assertEq("from frame", msg, "Expected message from frame");
    sendResponse("msg from back"); // Should not throw or anything like that.
    delayedNotifyPass("Received sendMessage from closing frame");
  });
}'''

SEND_MESSAGE_CONTENT_SCRIPT = r'''function sendMessage_contentScript(testType) {
  browser.runtime.sendMessage("from frame", reply => {
    // The frame has been removed, so we should not get this callback!
    browser.test.fail(`Unexpected reply: ${reply}`);
  });
  if (testType == "frame") {
    frameElement.remove();
  } else {
    browser.test.sendMessage("close-window");
  }
}'''

CONNECT_BACKGROUND = r'''function connect_background(delayedNotifyPass) {
  browser.runtime.onConnect.addListener(port => {
    browser.test.assertEq("port from frame", port.name);

    let disconnected = false;
    let hasMessage = false;
    port.onDisconnect.addListener(() => {
      browser.test.assertFalse(disconnected, "onDisconnect should fire once");
      disconnected = true;
      browser.test.assertTrue(
        hasMessage,
        "Expected onMessage before onDisconnect"
      );
      browser.test.assertEq(
        null,
        port.error,
        "The port is implicitly closed without errors when the other context unloads"
      );
      delayedNotifyPass("Received onDisconnect from closing frame");
    });
    port.onMessage.addListener(msg => {
      browser.test.assertFalse(hasMessage, "onMessage should fire once");
      hasMessage = true;
      browser.test.assertFalse(
        disconnected,
        "Should get message before disconnect"
      );
      browser.test.assertEq("from frame", msg, "Expected message from frame");
    });

    port.postMessage("reply to closing frame");
  });
}'''

CONNECT_CONTENT_SCRIPT = r'''function connect_contentScript(testType) {
  let isUnloading = false;
  addEventListener(
    "pagehide",
    () => {
      isUnloading = true;
    },
    { once: true }
  );

  let port = browser.runtime.connect({ name: "port from frame" });
  port.onMessage.addListener(msg => {
    // The background page sends a reply as soon as we call runtime.connect().
    // It is possible that the reply reaches this frame before the
    // window.close() request has been processed.
    if (!isUnloading) {
      browser.test.log(
        `Ignorting unexpected reply ("${msg}") because the page is not being unloaded.`
      );
      return;
    }

    // The frame has been removed, so we should not get a reply.
    browser.test.fail(`Unexpected reply: ${msg}`);
  });
  port.postMessage("from frame");

  // Removing the frame or window should disconnect the port.
  if (testType == "frame") {
    frameElement.remove();
  } else {
    browser.test.sendMessage("close-window");
  }
}'''

# Make a roundtrip between the background page and the test runner to make
# sure that we record a failure in case the content script's sendMessage or
# onMessage handlers are called even after the frame or window was removed.
DELAYED_NOTIFY_PASS = r'''function delayedNotifyPass(msg) {
  browser.test.onMessage.addListener((type, echoMsg) => {
    if (type == "pong") {
      browser.test.assertEq(msg, echoMsg, "Echoed reply should be the same");
      browser.test.notifyPass(msg);
    }
  });
  browser.test.log("Starting ping-pong to flush messages...");
  browser.test.sendMessage("ping", msg);
}'''


class UnloadFrameTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/data/file_sample.html': (200, HTML, PAGES['file_sample.html'].encode()),
        '/dummy': (200, HTML, b'<!DOCTYPE html><html></html>'),
    }

    # `test_type` is "window" or "frame".
    def create_test_extension(self, test_type, background_script, content_script):
        extension = self.load_extension(
            background=JS(background_script, DELAYED_NOTIFY_PASS),
            manifest={
                'content_scripts': [{
                    'js': ['contentscript.js'],
                    'all_frames': test_type == 'frame',
                    'matches': ['http://example.com/data/file_sample.html'],
                }],
            },
            files={
                'contentscript.js': JS(content_script, f'"{test_type}"'),
            })
        extension.startup()
        return extension

    def await_finish(self, extension, message):
        extension.send_message('pong', extension.await_message('ping'))
        extension.await_finish(message)

    def open_page_with_frame(self):
        content_page = self.open_tab('http://example.com/dummy')
        content_page.eval('''(() => {
            let frame = document.createElement("iframe");
            frame.src = "/data/file_sample.html";
            document.body.appendChild(frame);
        })()''')
        return content_page

    def test_01_testSendMessage_and_remove_frame(self):
        extension = self.create_test_extension(
            'frame', SEND_MESSAGE_BACKGROUND, SEND_MESSAGE_CONTENT_SCRIPT)

        content_page = self.open_page_with_frame()

        self.await_finish(extension, 'Received sendMessage from closing frame')
        self.browser.close_target(content_page)
        extension.unload()

    def test_02_testConnect_and_remove_frame(self):
        extension = self.create_test_extension(
            'frame', CONNECT_BACKGROUND, CONNECT_CONTENT_SCRIPT)

        content_page = self.open_page_with_frame()

        self.await_finish(extension, 'Received onDisconnect from closing frame')
        self.browser.close_target(content_page)
        extension.unload()

    def test_03_testConnect_and_remove_window(self):
        extension = self.create_test_extension(
            'window', CONNECT_BACKGROUND, CONNECT_CONTENT_SCRIPT)

        content_page = self.open_tab('http://example.com/data/file_sample.html')
        extension.await_message('close-window')
        self.browser.close_target(content_page)

        self.await_finish(extension, 'Received onDisconnect from closing frame')
        extension.unload()
