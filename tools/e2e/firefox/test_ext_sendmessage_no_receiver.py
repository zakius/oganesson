"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_sendmessage_no_receiver.html.

The add-ons' code is Firefox's. Left out: chrome.runtime.sendMessage() without
a callback returns undefined in a Manifest V2 background page (testFn with
`false`). Chromium gives it the promise that Firefox gives in Manifest V3 and
in content scripts."""

from extension_test_utils import JS
from firefox.head_mochitest import DIR, MochitestTest

TEST_FN = r'''async function testFn(expectPromise) {
  browser.test.assertEq(null, chrome.runtime.lastError, "no lastError before call");
  let retval = chrome.runtime.sendMessage("msg");
  browser.test.assertEq(null, chrome.runtime.lastError, "no lastError after call");
  if (expectPromise) {
    browser.test.assertTrue(retval instanceof Promise, "chrome.runtime.sendMessage should return a promise");
  }

  let isAsyncCall = false;
  retval = chrome.runtime.sendMessage("msg", reply => {
    browser.test.assertEq(undefined, reply, "no reply");
    browser.test.assertTrue(isAsyncCall, "chrome.runtime.sendMessage's callback must be called asynchronously");
    browser.test.assertEq(undefined, retval, "return value of chrome.runtime.sendMessage with callback");
    browser.test.assertEq("Could not establish connection. Receiving end does not exist.", chrome.runtime.lastError.message);
    browser.test.sendMessage("finished", retval);
  });
  isAsyncCall = true;
}'''

CONTENT_SCRIPT = JS(r'''async function contentScript() {
  await browser.test.assertRejects(
    browser.runtime.sendMessage("msg"),
    "Could not establish connection. Receiving end does not exist.");

  browser.test.notifyPass("sendMessage callback was invoked");
}''')


class SendmessageNoReceiverTest(MochitestTest):

    def test_01_content_script_sendMessage_without_listener(self):
        extension = self.load_extension(
            manifest={
                'content_scripts': [{
                    'js': ['contentscript.js'],
                    'matches': ['http://mochi.test/*/file_sample.html'],
                }],
            },
            files={
                'contentscript.js': CONTENT_SCRIPT,
            })

        extension.startup()

        win = self.open_tab(f'http://mochi.test:8888{DIR}/file_sample.html')
        extension.await_finish('sendMessage callback was invoked')
        self.browser.close_target(win)

        extension.unload()

    def test_02_content_script_chrome_sendMessage_without_listener(self):
        extension = self.load_extension(
            manifest={
                'manifest_version': 2,
                'content_scripts': [{
                    'js': ['contentscript.js'],
                    'matches': ['http://mochi.test/*/file_sample.html'],
                }],
            },
            # In MV2, chrome namespace in content scripts do get promises, however in
            # background pages they do not.
            background=JS(TEST_FN, 'false'),
            files={
                'contentscript.js': JS(TEST_FN, 'true'),
            })

        extension.startup()
        extension.await_message('finished')

        win = self.open_tab(f'http://mochi.test:8888{DIR}/file_sample.html')
        extension.await_message('finished')
        self.browser.close_target(win)

        extension.unload()

    def test_03_chrome_sendMessage_without_listener_v3(self):
        # We only test the background here because content script behavior
        # is independant of the manifest version.
        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
            },
            background=JS(TEST_FN, 'true'))

        extension.startup()

        extension.await_message('finished')

        extension.unload()
