"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_tabs_connect.html.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS
from firefox.head_mochitest import DIR, MochitestTest


class TabsConnectTest(MochitestTest):

    def test_01_tabs_connect_using_documentId(self):
        extension = self.load_extension(
            manifest={
                'content_scripts': [
                    {
                        'matches': [
                            # Note: for broader coverage this tests same-origin frames, and
                            # test_tabs_sendMessage_documentId tests cross-origin frame.
                            '*://*/*/file_with_same_origin_frame.html?tabs.connect',
                            '*://*/*/file_sample.html',
                        ],
                        'all_frames': True,
                        'js': ['cs.js'],
                    },
                ],
            },
            background=JS('''function() {
      browser.runtime.onMessage.addListener(async (msg, sender) => {
        // runtime.onMessage is called for the top frame, and the sub frame.
        browser.test.assertEq("cs_ready", msg, `Message from: ${sender.url}`);
        const documentId = sender.documentId;
        const tabId = sender.tab.id;
        browser.test.assertTrue(!!documentId, "sender.documentId is set");

        try {
          await new Promise(resolve => {
            let port = browser.tabs.connect(tabId, {
              documentId,
              name: `to_document_id:${documentId}`,
            });
            port.onDisconnect.addListener(() => {
              // Should never be called: other side triggers us when there is
              // an onConnect listener, so connect (by documentId) should
              // succeed. And we disconnect() from this side in the end.
              browser.test.fail("Unexpected onDisconnect for valid documentId");
              resolve();
            });
            port.onMessage.addListener(response => {
              browser.test.assertEq(
                "pong",
                response,
                `Got pong on port with correct documentId from ${sender.url}`
              );
              port.disconnect();
              resolve();
            });
            port.postMessage("ping");
          });

          browser.test.log("Testing tabs.connect() with invalid documentId");
          await new Promise(resolve => {
            let port = browser.tabs.connect(tabId, {
              documentId: "00000000-0000-0000-0000-000000000000",
            });
            port.onDisconnect.addListener(p => {
              browser.test.assertEq(
                "Could not establish connection. Receiving end does not exist.",
                p.error?.message,
                "Error when trying to connect() with invalid documentId"
              );
              resolve();
            });
            port.onMessage.addListener(() => {
              browser.test.fail("Unexpected port.onMessage on invalid port");
              resolve();
            });
          });
        } catch (e) {
          browser.test.fail(`Error: ${e} :: ${e.stack}`);
        }
        browser.test.sendMessage(sender.frameId ? "done:frame" : "done:top");
      });
    }'''),
            files={
                'cs.js': JS('''function() {
        browser.runtime.onConnect.addListener(port => {
          browser.test.assertEq(
            port.name?.replace(/^to_document_id:/, ""),
            browser.runtime.getDocumentId(window),
            `connect() for documentId reached onConnect of ${document.URL}`
          );
          port.onMessage.addListener(() => port.postMessage("pong"));
        });
        browser.runtime.sendMessage("cs_ready");
      }'''),
            })

        extension.startup()

        # We want a document with an iframe to make sure that passing documentId
        # causes the message to be sent to that frame only, instead of all frames.
        win = self.open_tab(
            f'http://mochi.test:8888{DIR}/file_with_same_origin_frame.html?tabs.connect')
        extension.await_message('done:frame')
        extension.await_message('done:top')
        self.browser.close_target(win)

        extension.unload()
