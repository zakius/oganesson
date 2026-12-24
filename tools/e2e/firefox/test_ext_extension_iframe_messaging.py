"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_extension_iframe_messaging.html.

The add-on's code is Firefox's. In Chromium the add-on's page in a website's
frame is a page as its others: it has their APIs and gets their messages. Left
out, so: the checks that it has no browser.tabs, and that the background's
runtime.sendMessage() and runtime.connect() don't reach it."""

from extension_test_utils import JS
from firefox.head_mochitest import DIR, MochitestTest

CONTENT_SCRIPT = JS(r'''function () {
        let iframe = document.createElement("iframe");
        iframe.src = browser.runtime.getURL("iframe.html");
        document.body.append(iframe);
      }''')

IFRAME_SCRIPT = JS(r'''async function () {
        browser.runtime.onMessage.addListener(async msg => {
          browser.test.assertEq(msg, "from-background", "Correct message.");
          return "iframe-response";
        });

        browser.runtime.onConnect.addListener(async port => {
          port.postMessage("port-message");
        });

        await browser.test.assertRejects(
          browser.runtime.sendMessage("from-iframe"),
          "Could not establish connection. Receiving end does not exist.",
          "No onMessage listener in the background."
        );

        await new Promise(resolve => {
          let port = browser.runtime.connect();
          port.onDisconnect.addListener(() => {
            browser.test.assertEq(
              port.error.message,
              "Could not establish connection. Receiving end does not exist.",
              "No onConnect listener in the background."
            );
            resolve();
          })
        });

        browser.test.sendMessage("iframe-done");
      }''')

BACKGROUND = JS(r'''function () {
      browser.test.onMessage.addListener(async () => {
        let [tab] = await browser.tabs.query({
          url: "http://mochi.test/*/file_sample.html",
        });
        let res = await browser.tabs.sendMessage(tab.id, "from-background");
        browser.test.assertEq(res, "iframe-response", "Correct response.");

        let port = browser.tabs.connect(tab.id);
        port.onMessage.addListener(msg => {
          browser.test.assertEq(msg, "port-message", "Correct port message.");
          browser.test.notifyPass("done");
        });
      })
    }''')


class ExtensionIframeMessagingTest(MochitestTest):

    def test_01_moz_extension_iframe_messaging(self):
        extension = self.load_extension(
            manifest={
                'content_scripts': [{
                    'js': ['cs.js'],
                    'matches': ['http://mochi.test/*/file_sample.html'],
                }],
                'web_accessible_resources': ['iframe.html'],
                'permissions': ['tabs'],
            },
            files={
                'cs.js': CONTENT_SCRIPT,
                'iframe.html': '<!doctype html><script src=iframe.js></script>',
                'iframe.js': IFRAME_SCRIPT,
            },
            background=BACKGROUND)

        extension.startup()

        win = self.open_tab(f'http://mochi.test:8888{DIR}/file_sample.html')
        extension.await_message('iframe-done')

        extension.send_message('run-background')
        extension.await_finish('done')
        self.browser.close_target(win)

        extension.unload()
