"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_runtime_connect_iframe.html.

The add-ons' code is Firefox's, as it is."""

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest

FRAME_BACKGROUND = JS(r'''async function background() {
  const FRAME_URL = "https://example.com/tests/toolkit/components/extensions/test/mochitest/file_sample.html";
  const FRAME_ORIGIN = new URL(FRAME_URL).origin;

  browser.runtime.onConnect.addListener(port => {
    // The next two assertions are the reason for this being a mochitest
    // instead of a xpcshell test.
    browser.test.assertEq(port.sender.tab, undefined, "Sender is not a tab");
    browser.test.assertEq(port.sender.frameId, undefined, "frameId unset");
    browser.test.assertEq(port.sender.documentId, port.name, "documentId matches getDocumentId(window)");
    browser.test.assertEq(port.sender.url, FRAME_URL, "Expected sender URL");
    browser.test.assertEq(port.sender.origin, FRAME_ORIGIN, "Expected sender origin");
    port.onMessage.addListener(msg => {
      browser.test.assertEq("pong", msg, "Reply from content script");
      port.disconnect();
    });
    port.postMessage("ping");
  });

  await browser.contentScripts.register({
    matches: [FRAME_URL],
    js: [{ file: "contentscript.js" }],
    allFrames: true,
  });

  let f = document.createElement("iframe");
  f.src = FRAME_URL;
  document.body.appendChild(f);
}''')

FRAME_CONTENT_SCRIPT = JS(r'''function contentScript() {
  browser.test.log(`Running content script at ${document.URL}`);

  let port = browser.runtime.connect({ name: browser.runtime.getDocumentId(window) });
  port.onMessage.addListener(msg => {
    browser.test.assertEq("ping", msg, "Expected message to content script");
    port.postMessage("pong");
  });
  port.onDisconnect.addListener(() => {
    browser.test.sendMessage("disconnected_in_content_script");
  });
}''')

TAB_BACKGROUND = JS(r'''async function background() {
  const TAB_URL = "https://example.org/tests/toolkit/components/extensions/test/mochitest/file_contains_iframe.html";
  const FRAME_URL = "https://example.org/tests/toolkit/components/extensions/test/mochitest/file_contains_img.html";
  const FRAME_ORIGIN = new URL(FRAME_URL).origin;

  let createdTab;
  browser.runtime.onConnect.addListener(port => {
    // The next two assertions are the reason for this being a mochitest
    // instead of a xpcshell test.
    browser.test.assertEq(port.sender.tab.url, TAB_URL, "Sender is the tab");
    browser.test.assertTrue(port.sender.frameId > 0, "frameId is set");
    browser.test.assertEq(port.sender.documentId, port.name, "documentId matches getDocumentId(window)");
    browser.test.assertEq(port.sender.url, FRAME_URL, "Expected sender URL");
    browser.test.assertEq(port.sender.origin, FRAME_ORIGIN, "Expected sender origin");

    browser.test.assertEq(createdTab.id, port.sender.tab.id, "Tab to close");
    browser.tabs.remove(port.sender.tab.id).then(() => {
      browser.test.sendMessage("tab_port_checked_and_tab_closed");
    });
  });

  await browser.contentScripts.register({
    matches: [FRAME_URL],
    js: [{ file: "contentscript.js" }],
    allFrames: true,
  });

  createdTab = await browser.tabs.create({ url: TAB_URL });
}''')

TAB_CONTENT_SCRIPT = JS(r'''function contentScript() {
  browser.test.log(`Running content script at ${document.URL}`);

  browser.runtime.connect({ name: browser.runtime.getDocumentId(window) });
}''')


class RuntimeConnectIframeTest(MochitestTest):

    # The purpose of this test is to verify that the port.sender properties are
    # not set for messages from iframes in background scripts.
    def test_01_connect_from_background_frame(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['https://example.com/*'],
            },
            files={
                'contentscript.js': FRAME_CONTENT_SCRIPT,
            },
            background=FRAME_BACKGROUND)
        extension.startup()
        extension.await_message('disconnected_in_content_script')
        extension.unload()

    # The test_ext_contentscript_fission_frame.html test already checks the
    # behavior of onConnect in cross-origin frames, so here we just limit the test
    # to checking that the port.sender properties are sensible.
    def test_02_connect_from_content_script_in_frame(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['https://example.org/*'],
            },
            files={
                'contentscript.js': TAB_CONTENT_SCRIPT,
            },
            background=TAB_BACKGROUND)
        extension.startup()
        extension.await_message('tab_port_checked_and_tab_closed')
        extension.unload()
