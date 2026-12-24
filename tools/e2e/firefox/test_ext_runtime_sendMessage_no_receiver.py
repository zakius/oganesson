"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_runtime_sendMessage_no_receiver.js.

The add-ons' code is Firefox's. Left out: chrome.runtime.sendMessage() without
a callback returns undefined in a Manifest V2 background page. Chromium gives
it the promise that Firefox gives in Manifest V3 and in content scripts."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''async function background() {
  await browser.test.assertRejects(
    browser.runtime.sendMessage("msg"),
    "Could not establish connection. Receiving end does not exist.",
    "Correct error when there are no receivers from background"
  );

  browser.test.sendMessage("sendMessage-error-bg");
}''')

PAGE = JS(r'''async function () {
  await browser.test.assertRejects(
    browser.runtime.sendMessage("msg"),
    "Could not establish connection. Receiving end does not exist.",
    "Correct error when there are no receivers from extension page"
  );

  browser.test.notifyPass("sendMessage-error-page");
}''')

CHROME_BACKGROUND = JS(r'''function background() {
  /* globals chrome */
  browser.test.assertEq(
    null,
    chrome.runtime.lastError,
    "no lastError before call"
  );
  let retval = chrome.runtime.sendMessage("msg");
  browser.test.assertEq(
    null,
    chrome.runtime.lastError,
    "no lastError after call"
  );

  let isAsyncCall = false;
  retval = chrome.runtime.sendMessage("msg", reply => {
    browser.test.assertEq(undefined, reply, "no reply");
    browser.test.assertTrue(
      isAsyncCall,
      "chrome.runtime.sendMessage's callback must be called asynchronously"
    );
    browser.test.assertEq(
      undefined,
      retval,
      "return value of chrome.runtime.sendMessage with callback"
    );
    browser.test.assertEq(
      "Could not establish connection. Receiving end does not exist.",
      chrome.runtime.lastError.message
    );
    browser.test.notifyPass("finished chrome.runtime.sendMessage");
  });
  isAsyncCall = true;
}''')


class RuntimeSendMessageNoReceiverTest(FirefoxTest):

    def test_01_sendMessage_without_listener(self):
        extension = self.load_extension(
            background=BACKGROUND,
            files={
                'page.html': '<!doctype><meta charset=utf-8><script src="page.js"></script>',
                'page.js': PAGE,
            })
        extension.startup()
        extension.await_message('sendMessage-error-bg')

        page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        extension.await_finish('sendMessage-error-page')
        self.browser.close_target(page)

        extension.unload()

    def test_02_chrome_sendMessage_without_listener(self):
        extension = self.load_extension(background=CHROME_BACKGROUND)
        extension.startup()

        extension.await_finish('finished chrome.runtime.sendMessage')

        extension.unload()
