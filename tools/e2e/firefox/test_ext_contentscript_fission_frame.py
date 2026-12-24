"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_contentscript_fission_frame.html.

The add-on's code is Firefox's, but for its three tabs.executeScript() calls
with allFrames, which are left out: the add-on has access to the frame's site
only, and Chromium refuses the call when it has none to the tab's own page."""

from extension_test_utils import JS
from firefox.head_mochitest import DIR, MochitestTest


class ContentScriptFissionFrameTest(MochitestTest):
    routes = {f'{DIR}/file_with_xorigin_frame.html': (200, {'Content-Type': 'text/html'}, f'''<!DOCTYPE HTML>
<meta charset="utf-8">

<img src="file_image_great.png"/>
Load a cross-origin iframe from example.net <p>
<iframe src="https://example.net{DIR}/file_sample.html"></iframe>
'''.encode())}

    def load_test_extension(self):
        return self.load_extension(
            manifest={
                'content_scripts': [{
                    'matches': ['https://example.net/*/file_sample.html'],
                    'all_frames': True,
                    'js': ['cs.js'],
                }],
                'permissions': ['https://example.net/'],
            },
            background=JS('''() => {
      browser.runtime.onConnect.addListener(port => {
        port.onMessage.addListener(async num => {
          let { tab, url, frameId } = port.sender;

          browser.test.assertTrue(frameId > 0, "sender frameId is ok");
          browser.test.assertTrue(url.endsWith("file_sample.html"), "url is ok");

          let result = await browser.tabs.sendMessage(tab.id, num);
          port.postMessage(result);
          port.disconnect();
        });
      });
    }'''),
            files={'cs.js': JS('''() => {
        let text = document.getElementById("test").textContent;
        browser.test.assertEq(text, "Sample text", "CS can access page DOM");

        let manifest = browser.runtime.getManifest();
        browser.test.assertEq(manifest.version, "1.0");
        browser.test.assertEq(manifest.name, "Generated extension");

        browser.runtime.onMessage.addListener(async num => {
          browser.test.log("content script received tabs.sendMessage");
          return num * 3;
        })

        let response;
        window.sharedVal = 357;

        let port = browser.runtime.connect();
        port.onMessage.addListener(num => {
          response = num;
        });
        port.onDisconnect.addListener(() => {
          browser.test.assertEq(response, 21, "Got correct response");
          browser.test.notifyPass();
        });
        port.postMessage(7);
      }''')})

    def test_content_script_cross_origin_frame(self):
        extension = self.load_test_extension()
        extension.startup()
        # Load a page, test content scripts in new frame with extension loaded.
        page = self.open_tab(f'https://example.org{DIR}/file_with_xorigin_frame.html')
        extension.await_finish()
        extension.unload()

        # Load second extension, test content scripts in existing frame.
        extension = self.load_test_extension()
        extension.startup()
        extension.await_finish()
        self.browser.close_target(page)
        extension.unload()
