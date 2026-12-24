"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_sendmessage_doublereply.html.

The add-on's code is Firefox's, as it is. The window that Firefox's test opens
is a tab here."""

from extension_test_utils import JS
from firefox.head_mochitest import DIR, MochitestTest

BACKGROUND = JS(r'''function background() {
  // Add two listeners that both send replies. We're supposed to ignore all but one
  // of them. Which one is chosen is non-deterministic.

  browser.runtime.onMessage.addListener((msg, sender, sendReply) => {
    browser.test.assertTrue(sender.tab.url.endsWith("file_sample.html"), "sender url correct");

    if (msg == "getreply") {
      sendReply("reply1");
    }
  });

  browser.runtime.onMessage.addListener((msg, sender, sendReply) => {
    browser.test.assertTrue(sender.tab.url.endsWith("file_sample.html"), "sender url correct");

    if (msg == "getreply") {
      sendReply("reply2");
    }
  });

  function sleep(callback, n = 10) {
    if (n == 0) {
      callback();
    } else {
      setTimeout(function() { sleep(callback, n - 1); }, 0);
    }
  }

  let done_count = 0;
  browser.runtime.onMessage.addListener((msg, sender) => {
    browser.test.assertTrue(sender.tab.url.endsWith("file_sample.html"), "sender url correct");

    if (msg == "done") {
      done_count++;
      browser.test.assertEq(done_count, 1, "got exactly one reply");

      // Go through the event loop a few times to make sure we don't get multiple replies.
      sleep(function() {
        browser.test.notifyPass("sendmessage_doublereply");
      });
    }
  });
}''')

CONTENT_SCRIPT = JS(r'''function contentScript() {
  browser.runtime.sendMessage("getreply", function(resp) {
    if (resp != "reply1" && resp != "reply2") {
      return; // test failed
    }
    browser.runtime.sendMessage("done");
  });
}''')


class SendmessageDoublereplyTest(MochitestTest):

    def test_01_contentscript(self):
        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'permissions': ['tabs'],
                'content_scripts': [{
                    'matches': ['http://mochi.test/*/file_sample.html'],
                    'js': ['content_script.js'],
                    'run_at': 'document_start',
                }],
            },
            files={
                'content_script.js': CONTENT_SCRIPT,
            })
        extension.startup()

        win = self.open_tab(f'http://mochi.test:8888{DIR}/file_sample.html')
        extension.await_finish('sendmessage_doublereply')

        self.browser.close_target(win)

        extension.unload()
