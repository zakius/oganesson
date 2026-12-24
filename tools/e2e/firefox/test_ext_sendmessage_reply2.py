"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_sendmessage_reply2.html.

The add-ons' code is Firefox's. The sender of a message within an add-on has
the add-on's own runtime.id, which is this browser's extension ID, where
Firefox has the Gecko ID; the sender of another add-on's message has its Gecko
ID, as in Firefox."""

import json
import random

from extension_test_utils import JS
from firefox.head_mochitest import DIR, MochitestTest

BACKGROUND_SCRIPT = r'''function backgroundScript(token, id, otherId) {
  browser.runtime.onMessage.addListener((msg, sender, sendReply) => {
    browser.test.assertEq(browser.runtime.id, sender.id, `${id}: Got expected sender ID`);

    if (msg === `content-${token}`) {
      browser.test.assertTrue(sender.tab.url.endsWith("file_sample.html"),
                              `${id}: sender url correct`);

      let tabId = sender.tab.id;
      browser.tabs.sendMessage(tabId, `${token}-contentMessage`);

      sendReply(`${token}-done`);
    } else if (msg === `tab-${token}`) {
      browser.runtime.sendMessage(otherId, `${otherId}-tabMessage`);
      browser.runtime.sendMessage(`${token}-tabMessage`);

      sendReply(`${token}-done`);
    } else {
      browser.test.fail(`${id}: Unexpected runtime message received: ${msg} ${JSON.stringify(sender)}`);
    }
  });

  browser.runtime.onMessageExternal.addListener((msg, sender, sendReply) => {
    browser.test.assertEq(otherId, sender.id, `${id}: Got expected external sender ID`);

    if (msg === `content-${id}`) {
      browser.test.assertTrue(sender.tab.url.endsWith("file_sample.html"),
                              `${id}: external sender url correct`);

      sendReply(`${otherId}-done`);
    } else if (msg === `tab-${id}`) {
      sendReply(`${otherId}-done`);
    } else if (msg !== `${id}-tabMessage`) {
      browser.test.fail(`${id}: Unexpected runtime external message received: ${msg} ${JSON.stringify(sender)}`);
    }
  });

  browser.tabs.create({url: "tab.html"});
}'''

CONTENT_SCRIPT = r'''function contentScript(token, id, otherId) {
  let gotContentMessage = false;
  browser.runtime.onMessage.addListener((msg, sender) => {
    browser.test.assertEq(browser.runtime.id, sender.id, `${id}: Got expected sender ID`);

    browser.test.assertEq(`${token}-contentMessage`, msg,
                          `${id}: Correct content script message`);
    if (msg === `${token}-contentMessage`) {
      gotContentMessage = true;
    }
  });

  Promise.all([
    browser.runtime.sendMessage(otherId, `content-${otherId}`).then(resp => {
      browser.test.assertEq(`${id}-done`, resp, `${id}: Correct content script external response token`);
    }),

    browser.runtime.sendMessage(`content-${token}`).then(resp => {
      browser.test.assertEq(`${token}-done`, resp, `${id}: Correct content script response token`);
    }).catch(e => {
      browser.test.fail(`content-${token} rejected with ${e.message}`);
    }),
  ]).then(() => {
    browser.test.assertTrue(gotContentMessage, `${id}: Got content script message`);

    browser.test.sendMessage("content-script-done");
  });
}'''

TAB_SCRIPT = r'''async function tabScript(token, id, otherId) {
  let gotTabMessage = false;
  browser.runtime.onMessage.addListener((msg, sender) => {
    browser.test.assertEq(browser.runtime.id, sender.id, `${id}: Got expected sender ID`);

    if (String(msg).startsWith("content-")) {
      return;
    }

    browser.test.assertEq(`${token}-tabMessage`, msg,
                          `${id}: Correct tab script message`);
    if (msg === `${token}-tabMessage`) {
      gotTabMessage = true;
    }
  });

  browser.test.sendMessage("tab-script-loaded");

  await new Promise(resolve => {
    const listener = (msg) => {
      if (msg !== "run-tab-script") {
        return;
      }
      browser.test.onMessage.removeListener(listener);
      resolve();
    };
    browser.test.onMessage.addListener(listener);
  });

  Promise.all([
    browser.runtime.sendMessage(otherId, `tab-${otherId}`).then(resp => {
      browser.test.assertEq(`${id}-done`, resp, `${id}: Correct tab script external response token`);
    }),

    browser.runtime.sendMessage(`tab-${token}`).then(resp => {
      browser.test.assertEq(`${token}-done`, resp, `${id}: Correct tab script response token`);
    }),
  ]).then(() => {
    browser.test.assertTrue(gotTabMessage, `${id}: Got tab script message`);

    window.close();

    browser.test.sendMessage("tab-script-done");
  });
}'''

TAB_HTML = '''<!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
            <script src="tab.js"></script>
          </head>
        </html>'''


class SendmessageReply2Test(MochitestTest):

    def make_extension(self, id_, other_id):
        args = [json.dumps(arg) for arg in (random.random(), id_, other_id)]
        return self.load_extension(
            background=JS(BACKGROUND_SCRIPT, *args),
            manifest={
                'browser_specific_settings': {'gecko': {'id': id_}},

                'permissions': ['tabs'],

                'content_scripts': [{
                    'matches': ['http://mochi.test/*/file_sample.html'],
                    'js': ['content_script.js'],
                    'run_at': 'document_start',
                }],
            },
            files={
                'tab.html': TAB_HTML,
                'tab.js': JS(TAB_SCRIPT, *args),
                'content_script.js': JS(CONTENT_SCRIPT, *args),
            })

    def test_01_contentscript(self):
        id1 = 'sendmessage1@mochitest.mozilla.org'
        id2 = 'sendmessage2@mochitest.mozilla.org'

        extension1 = self.make_extension(id1, id2)
        extension2 = self.make_extension(id2, id1)

        extension1.startup()
        extension2.startup()
        extension1.await_message('tab-script-loaded')
        extension2.await_message('tab-script-loaded')

        extension1.send_message('run-tab-script')
        extension2.send_message('run-tab-script')

        win = self.open_tab(f'http://mochi.test:8888{DIR}/file_sample.html')

        extension1.await_message('content-script-done')
        extension2.await_message('content-script-done')
        extension1.await_message('tab-script-done')
        extension2.await_message('tab-script-done')

        self.browser.close_target(win)

        extension1.unload()
        extension2.unload()
