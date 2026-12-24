"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_external_messaging.html.

The add-ons' code is Firefox's, except uneval(), which is Gecko's: the
messages of failed checks use JSON.stringify()."""

import json

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest

BACKGROUND_SCRIPT = r'''function backgroundScript(id, otherId) {
  browser.runtime.onMessage.addListener((msg, sender) => {
    browser.test.fail(`Got unexpected message: ${JSON.stringify(msg)} ${JSON.stringify(sender)}`);
  });

  browser.runtime.onConnect.addListener(port => {
    browser.test.fail(`Got unexpected connection: ${JSON.stringify(port.sender)}`);
  });

  browser.runtime.onMessageExternal.addListener((msg, sender) => {
    browser.test.assertEq(otherId, sender.id, `${id}: Got expected external sender ID`);
    browser.test.assertEq(`helo-${id}`, msg, "Got expected message");

    browser.test.sendMessage("onMessage-done");

    return Promise.resolve(`ehlo-${otherId}`);
  });

  browser.runtime.onConnectExternal.addListener(port => {
    browser.test.assertEq(otherId, port.sender.id, `${id}: Got expected external connecter ID`);

    port.onMessage.addListener(msg => {
      browser.test.assertEq(`helo-${id}`, msg, "Got expected port message");

      port.postMessage(`ehlo-${otherId}`);

      browser.test.sendMessage("onConnect-done");
    });
  });

  browser.test.onMessage.addListener(msg => {
    if (msg === "go") {
      browser.runtime.sendMessage(otherId, `helo-${otherId}`).then(result => {
        browser.test.assertEq(`ehlo-${id}`, result, "Got expected reply");
        browser.test.sendMessage("sendMessage-done");
      });

      let port = browser.runtime.connect(otherId);
      port.postMessage(`helo-${otherId}`);

      port.onMessage.addListener(msg => {
        port.disconnect();

        browser.test.assertEq(msg, `ehlo-${id}`, "Got expected port reply");
        browser.test.sendMessage("connect-done");
      });
    }
  });
}'''


class ExternalMessagingTest(MochitestTest):

    def make_extension(self, id_, other_id):
        return self.load_extension(
            background=JS(BACKGROUND_SCRIPT, json.dumps(id_), json.dumps(other_id)),
            manifest={
                'browser_specific_settings': {'gecko': {'id': id_}},
            })

    def test_01_contentscript(self):
        id1 = 'foo-message@mochitest.mozilla.org'
        id2 = 'bar-message@mochitest.mozilla.org'

        extension1 = self.make_extension(id1, id2)
        extension2 = self.make_extension(id2, id1)

        extension1.startup()
        extension2.startup()

        extension1.send_message('go')
        extension2.send_message('go')

        for message in ('sendMessage-done', 'onMessage-done', 'connect-done', 'onConnect-done'):
            extension1.await_message(message)
            extension2.await_message(message)

        extension1.unload()
        extension2.unload()
