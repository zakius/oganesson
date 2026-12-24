"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_runtime_sendMessage_args.js.

The add-ons' code is Firefox's, as it is. The sender of a message within an
add-on has the add-on's own runtime.id, which is this browser's extension ID;
the sender of another add-on's message has its Gecko ID, as in Firefox. An
`undefined` argument doesn't fit in the harness's JSON, so the background's
browser.test.onMessage gets it through DevTools."""

from extension_test_utils import JS, FirefoxTest

ID1 = 'sendMessage1@tests.mozilla.org'
ID2 = 'sendMessage2@tests.mozilla.org'

BACKGROUND1 = JS(r'''function background() {
  browser.test.onMessage.addListener((...args) => {
    browser.runtime.sendMessage(...args);
  });

  let frame = document.createElement("iframe");
  frame.src = "page.html";
  document.body.appendChild(frame);
}''')

PAGE = JS(r'''function () {
  browser.runtime.onMessage.addListener((msg, sender) => {
    browser.test.sendMessage("received-page", { msg, sender });
  });
  // Let them know we're done loading the page.
  browser.test.sendMessage("page-ready");
}''')

BACKGROUND2 = JS(r'''function background() {
  browser.runtime.onMessageExternal.addListener((msg, sender) => {
    browser.test.sendMessage("received-external", { msg, sender });
  });
}''')

BADID_BACKGROUND = JS(r'''async function background() {
  await browser.test.assertRejects(
    browser.runtime.sendMessage("badid@test-extension", "fake-message"),
    /Could not establish connection. Receiving end does not exist./,
    "Got the expected error message on sendMessage to badid ext"
  );
  browser.test.sendMessage("test-done");
}''')


class RuntimeSendMessageArgsTest(FirefoxTest):

    def test_01_args(self):
        extension1 = self.load_extension(
            background=BACKGROUND1,
            manifest={'browser_specific_settings': {'gecko': {'id': ID1}}},
            files={
                'page.js': PAGE,
                'page.html': '<!DOCTYPE html><meta charset="utf-8"><script src="page.js"></script>',
            })
        extension2 = self.load_extension(
            background=BACKGROUND2,
            manifest={'browser_specific_settings': {'gecko': {'id': ID2}}})

        extension1.startup()
        extension2.startup()
        extension1.await_message('page-ready')
        background = self.browser.extension_background(extension1.id)
        self.addCleanup(background.close)

        # Check that a message was sent within extension1.
        def check_local_message(msg):
            result = extension1.await_message('received-page')
            self.is_(result['msg'], msg, 'Received internal message')
            self.is_(result['sender']['id'], extension1.id, 'Received correct sender id')

        # Check that a message was sent from extension1 to extension2.
        def check_remote_message(msg):
            result = extension2.await_message('received-external')
            self.is_(result['msg'], msg, 'Received cross-extension message')
            self.is_(result['sender']['id'], ID1, 'Received correct sender id')

        # sendMessage() takes 3 arguments:
        #  optional extensionID
        #  mandatory message
        #  optional options
        # Due to this insane design we parse its arguments manually.  This
        # test is meant to cover all the combinations.

        # A single null or undefined argument is allowed, and represents the message
        extension1.send_message(None)
        check_local_message(None)

        # With one argument, it must be just the message
        extension1.send_message('message')
        check_local_message('message')

        # With two arguments, these cases should be treated as (extensionID, message)
        extension1.send_message(ID2, 'message')
        check_remote_message('message')

        extension1.send_message(ID2, {'msg': 'message'})
        check_remote_message({'msg': 'message'})

        # And these should be (message, options)
        extension1.send_message('message', {})
        check_local_message('message')

        # or (message, non-callback), pick your poison
        background.eval('void __fxtestDeliver(["message", undefined])')
        check_local_message('message')

        # With three arguments, we send a cross-extension message
        extension1.send_message(ID2, 'message', {})
        check_remote_message('message')

        # Even when the last one is null or undefined
        background.eval(f'void __fxtestDeliver(["{ID2}", "message", undefined])')
        check_remote_message('message')

        # The four params case is unambigous, so we allow null as a (non-) callback
        extension1.send_message(ID2, 'message', {}, None)
        check_remote_message('message')

        extension1.unload()
        extension2.unload()

    def test_02_sendMessage_to_badid(self):
        extension = self.load_extension(background=BADID_BACKGROUND)

        extension.startup()
        extension.await_message('test-done')
        extension.unload()
