"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_runtime_connect2.html.

The add-ons' code is Firefox's, as it is. The window that Firefox's test opens
is a tab here."""

import json
import random

from extension_test_utils import JS
from firefox.head_mochitest import DIR, MochitestTest

BACKGROUND_SCRIPT = r'''function backgroundScript(token) {
  browser.runtime.onMessage.addListener(msg => {
    browser.test.assertEq(msg, "done");
    browser.test.notifyPass("sendmessage_reply");
  });

  browser.runtime.onConnect.addListener(port => {
    browser.test.assertTrue(port.sender.url.endsWith("file_sample.html"), "sender url correct");
    browser.test.assertTrue(port.sender.tab.url.endsWith("file_sample.html"), "sender url correct");
    browser.test.assertEq(new URL(port.sender.url).origin, port.sender.origin, "sender origin correct");

    let tabId = port.sender.tab.id;
    browser.tabs.connect(tabId, {name: token});

    browser.test.assertEq(port.name, token, "token matches");
    port.postMessage(token + "-done");
  });

  browser.test.sendMessage("background-ready");
}'''

CONTENT_SCRIPT = r'''function contentScript(token) {
  let gotTabMessage = false;
  let badTabMessage = false;
  browser.runtime.onConnect.addListener(port => {
    if (port.name == token) {
      gotTabMessage = true;
    } else {
      badTabMessage = true;
    }
    port.disconnect();
  });

  let port = browser.runtime.connect(null, {name: token});
  port.onMessage.addListener(function(msg) {
    if (msg != token + "-done" || !gotTabMessage || badTabMessage) {
      return; // test failed
    }

    // FIXME: Removing this line causes the test to fail:
    // resource://gre/modules/ExtensionUtils.jsm, line 651: NS_ERROR_NOT_INITIALIZED
    port.disconnect();
    browser.runtime.sendMessage("done");
  });
}'''


class RuntimeConnect2Test(MochitestTest):

    def make_extension(self):
        token = json.dumps(str(random.random()))
        return self.load_extension(
            background=JS(BACKGROUND_SCRIPT, token),
            manifest={
                'permissions': ['tabs'],
                'content_scripts': [{
                    'matches': ['http://mochi.test/*/file_sample.html'],
                    'js': ['content_script.js'],
                    'run_at': 'document_idle',
                }],
            },
            files={
                'content_script.js': JS(CONTENT_SCRIPT, token),
            })

    def test_01_contentscript(self):
        extension1 = self.make_extension()
        extension2 = self.make_extension()
        extension1.startup()
        extension2.startup()

        extension1.await_message('background-ready')
        extension2.await_message('background-ready')

        win = self.open_tab(f'http://mochi.test:8888{DIR}/file_sample.html')

        extension1.await_finish('sendmessage_reply')
        extension2.await_finish('sendmessage_reply')

        self.browser.close_target(win)

        extension1.unload()
        extension2.unload()
