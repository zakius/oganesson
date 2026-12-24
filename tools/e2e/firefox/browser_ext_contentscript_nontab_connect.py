"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_contentscript_nontab_connect.js.

The add-on's code is Firefox's, as it is. Firefox opens a sidebar as its
add-on is installed; the test opens it here."""

from extension_test_utils import JS, FirefoxTest
from firefox.head import show_sidebar
from firefox.head_contentscript import html

EXTENSION_SCRIPT = JS('''function extensionScript() {
  let FRAME_URL = browser.runtime.getManifest().content_scripts[0].matches[0];
  // Cannot use :8888 in the manifest because of bug 1468162.
  FRAME_URL = FRAME_URL.replace("mochi.test", "mochi.test:8888");
  let FRAME_ORIGIN = new URL(FRAME_URL).origin;

  browser.runtime.onConnect.addListener(port => {
    browser.test.assertEq(port.sender.tab, undefined, "Sender is not a tab");
    browser.test.assertEq(port.sender.frameId, undefined, "frameId unset");
    browser.test.assertEq(
      port.sender.documentId,
      port.name,
      "documentId matches getDocumentId(window)"
    );
    browser.test.assertEq(port.sender.url, FRAME_URL, "Expected sender URL");
    browser.test.assertEq(
      port.sender.origin,
      FRAME_ORIGIN,
      "Expected sender origin"
    );

    port.onMessage.addListener(msg => {
      browser.test.assertEq("pong", msg, "Reply from content script");
      port.disconnect();
    });
    port.postMessage("ping");
  });

  browser.test.log(`Going to open ${FRAME_URL} at ${location.pathname}`);
  let f = document.createElement("iframe");
  f.src = FRAME_URL;
  document.body.appendChild(f);
}''')
CONTENT_SCRIPT = JS('''function contentScript() {
  browser.test.log(`Running content script at ${document.URL}`);

  let port = browser.runtime.connect({
    name: browser.runtime.getDocumentId(window),
  });
  port.onMessage.addListener(msg => {
    browser.test.assertEq("ping", msg, "Expected message to content script");
    port.postMessage("pong");
  });
  port.onDisconnect.addListener(() => {
    browser.test.sendMessage("disconnected_in_content_script");
  });
}''')


class ContentScriptNontabConnectTest(FirefoxTest):
    hosts = ('mochi.test',)
    routes = {'/': html('<!DOCTYPE html><title>mochitest</title>')}

    def make_extension(self, query, files=None, background=None, **manifest):
        return self.load_extension(
            manifest={
                'content_scripts': [{
                    'matches': [f'http://mochi.test/?{query}'],
                    'js': ['contentscript.js'],
                    'all_frames': True,
                }],
                **manifest,
            },
            files={'contentscript.js': CONTENT_SCRIPT, **(files or {})},
            background=background)

    def page_files(self, name):
        return {
            f'{name}.html': '<!DOCTYPE html><meta charset="utf-8"><body>'
                            f'<script src="{name}.js"></script></body>',
            f'{name}.js': EXTENSION_SCRIPT,
        }

    def test_connect_from_background_frame(self):
        extension = self.make_extension('background', background=EXTENSION_SCRIPT)
        extension.startup()
        extension.await_message('disconnected_in_content_script')
        extension.unload()

    def test_connect_from_sidebar_panel(self):
        extension = self.make_extension('sidebar', self.page_files('sidebar'),
                                        sidebar_action={'default_panel': 'sidebar.html'})
        extension.startup()
        show_sidebar(self, extension)
        extension.await_message('disconnected_in_content_script')
        extension.unload()

    def test_connect_from_browser_action_popup(self):
        extension = self.make_extension(
            'browser_action_popup', self.page_files('popup'),
            browser_action={'default_popup': 'popup.html', 'default_area': 'navbar'})
        extension.startup()
        popup = self.browser.open_popup(extension.id)
        extension.await_message('disconnected_in_content_script')
        self.browser.close_target(popup)
        extension.unload()
