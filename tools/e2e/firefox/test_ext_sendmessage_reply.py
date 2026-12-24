"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_sendmessage_reply.html.

The add-on's code is Firefox's, as it is. The window that Firefox's test opens
is a tab here."""

from extension_test_utils import JS
from firefox.head_mochitest import DIR, MochitestTest

BACKGROUND = JS(r'''function background() {
  browser.runtime.onMessage.addListener((msg, sender, sendReply) => {
    browser.test.assertTrue(sender.tab.url.endsWith("file_sample.html"), "sender url correct");

    if (msg == 0) {
      sendReply("reply1");
    } else if (msg == 1) {
      window.setTimeout(function() {
        sendReply("reply2");
      }, 0);
      return true;
    } else if (msg == 2) {
      browser.test.notifyPass("sendmessage_reply");
    }
  });
}''')

CONTENT_SCRIPT = JS(r'''function contentScript() {
  browser.runtime.sendMessage(0, function(resp1) {
    if (resp1 != "reply1") {
      return; // test failed
    }
    browser.runtime.sendMessage(1, function(resp2) {
      if (resp2 != "reply2") {
        return; // test failed
      }
      browser.runtime.sendMessage(2);
    });
  });
}''')


class SendmessageReplyTest(MochitestTest):

    def test_01_contentscript(self):
        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'permissions': ['tabs'],
                'content_scripts': [{
                    'matches': ['http://mochi.test/*/file_sample.html'],
                    'js': ['content_script.js'],
                    'run_at': 'document_idle',
                }],
            },
            files={
                'content_script.js': CONTENT_SCRIPT,
            })
        extension.startup()

        win = self.open_tab(f'http://mochi.test:8888{DIR}/file_sample.html')
        extension.await_finish('sendmessage_reply')

        self.browser.close_target(win)

        extension.unload()
