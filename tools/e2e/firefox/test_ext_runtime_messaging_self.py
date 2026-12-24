"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_runtime_messaging_self.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''async function background() {
  browser.runtime.onMessage.addListener(msg => {
    browser.test.assertEq("msg from child", msg);
    browser.test.sendMessage(
      "sendMessage did not call same-frame onMessage"
    );
  });

  browser.test.onMessage.addListener(msg => {
    browser.test.assertEq(
      "sendMessage with a listener in another frame",
      msg
    );
    browser.runtime.sendMessage("should only reach another frame");
  });

  await browser.test.assertRejects(
    browser.runtime.sendMessage("should not trigger same-frame onMessage"),
    "Could not establish connection. Receiving end does not exist."
  );

  browser.runtime.onConnect.addListener(port => {
    browser.test.assertEq("from-frame", port.name);
    browser.runtime.connect({ name: "from-bg-2" });
  });

  await new Promise(resolve => {
    let port = browser.runtime.connect({ name: "from-bg-1" });
    port.onDisconnect.addListener(() => {
      browser.test.assertEq(
        "Could not establish connection. Receiving end does not exist.",
        port.error.message
      );
      resolve();
    });
  });

  let anotherFrame = document.createElement("iframe");
  anotherFrame.src = browser.runtime.getURL("extensionpage.html");
  document.body.appendChild(anotherFrame);
}''')

LAST_SCRIPT = JS(r'''function lastScript() {
  browser.runtime.onMessage.addListener(msg => {
    browser.test.assertEq("should only reach another frame", msg);
    browser.runtime.sendMessage("msg from child");
  });
  browser.test.sendMessage("sendMessage callback called");

  browser.runtime.onConnect.addListener(port => {
    browser.test.assertEq("from-bg-2", port.name);
    browser.test.sendMessage("connect did not call same-frame onConnect");
  });
  browser.runtime.connect({ name: "from-frame" });
}''')


class RuntimeMessagingSelfTest(FirefoxTest):

    def test_01_messaging_to_self_should_not_trigger_onMessage_onConnect(self):
        extension = self.load_extension(
            background=BACKGROUND,
            files={
                'lastScript.js': LAST_SCRIPT,
                'extensionpage.html': '<!DOCTYPE html><meta charset="utf-8"><script src="lastScript.js"></script>',
            })
        extension.startup()

        extension.await_message('sendMessage callback called')
        extension.send_message('sendMessage with a listener in another frame')

        extension.await_message('connect did not call same-frame onConnect')
        extension.await_message('sendMessage did not call same-frame onMessage')

        extension.unload()
