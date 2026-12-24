"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_runtime_sendMessage_multiple.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''function background() {
  browser.test.onMessage.addListener(async msg => {
    if (msg !== "startTest") {
      return;
    }
    try {
      let res = await browser.runtime.sendMessage("msg_from_bg");
      browser.test.assertEq(0, res, "Result from onMessage");
      browser.test.notifyPass("handled_onMessage");
    } catch (e) {
      browser.test.fail(`Unexpected error: ${e.message} :: ${e.stack}`);
      browser.test.notifyFail("handled_onMessage");
    }
  });
}''')

TAB = JS(r'''() => {
  let where = location.search.slice(1);
  let resolveOnMessage;
  browser.runtime.onMessage.addListener(async msg => {
    browser.test.assertEq("msg_from_bg", msg, `onMessage at ${where}`);
    browser.test.sendMessage(`received:${where}`);
    return new Promise(resolve => {
      resolveOnMessage = resolve;
    });
  });
  browser.test.onMessage.addListener(msg => {
    if (msg === `resolveOnMessage:${where}`) {
      resolveOnMessage(0);
    }
  });
}''')


class RuntimeSendMessageMultipleTest(FirefoxTest):

    # Regression test for bug 1655624: When there are multiple onMessage receivers
    # that both handle the response asynchronously, destroying the context of one
    # recipient should not prevent the other recipient from sending a reply.
    def test_01_onMessage_ignores_destroyed_contexts(self):
        extension = self.load_extension(
            background=BACKGROUND,
            files={
                'tab.html': '''
        <!DOCTYPE html><meta charset="utf-8">
        <script src="tab.js"></script>
      ''',
                'tab.js': TAB,
            })
        extension.startup()
        tab_to_close_early = self.open_tab(
            f'chrome-extension://{extension.id}/tab.html?tabToCloseEarly')
        tab_to_respond = self.open_tab(f'chrome-extension://{extension.id}/tab.html?tabToRespond')
        extension.send_message('startTest')
        extension.await_message('received:tabToCloseEarly')
        extension.await_message('received:tabToRespond')
        self.browser.close_target(tab_to_close_early)
        extension.send_message('resolveOnMessage:tabToRespond')
        extension.await_finish('handled_onMessage')
        self.browser.close_target(tab_to_respond)
        extension.unload()
