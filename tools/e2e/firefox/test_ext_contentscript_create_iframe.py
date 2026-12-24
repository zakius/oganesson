"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_create_iframe.js.

Left out:
- That the frame has no tabs and windows APIs: an add-on's own page in a
  frame of a web page has all of its APIs in Chromium, and its background
  page can do as much for it.
- What the frame's APIs do once the add-on is unloaded: Firefox's dead
  objects.
"""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import data_routes


class ContentScriptCreateIframeTest(FirefoxTest):
    hosts = ('example.com',)
    routes = data_routes('file_sample.html')

    def test_contentscript_create_iframe(self):
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'contentscript@tests.mozilla.org'}},
                'content_scripts': [{
                    'matches': ['http://example.com/data/file_sample.html'],
                    'js': ['content_script.js'],
                    'run_at': 'document_idle',
                }],
                'web_accessible_resources': ['content_script_iframe.html'],
            },
            background=JS('''function background() {
    browser.runtime.onMessage.addListener(msg => {
      let { name, manifest, testGetManifest } = msg;

      let {
        browser_specific_settings: {
          gecko: { id: expectedManifestGeckoId },
        },
      } = chrome.runtime.getManifest();
      let {
        browser_specific_settings: {
          gecko: { id: actualManifestGeckoId },
        },
      } = manifest;

      browser.test.assertEq(
        actualManifestGeckoId,
        expectedManifestGeckoId,
        "the add-on manifest should be accessible from the created iframe"
      );

      let {
        browser_specific_settings: {
          gecko: { id: testGetManifestGeckoId },
        },
      } = testGetManifest;

      browser.test.assertEq(
        testGetManifestGeckoId,
        expectedManifestGeckoId,
        "GET_MANIFEST() returns manifest data before extension unload"
      );

      browser.test.sendMessage(name);
    });
  }'''),
            files={
                'content_script.js': JS('''() => {
        let iframe = document.createElement("iframe");
        iframe.src = browser.runtime.getURL("content_script_iframe.html");
        document.body.appendChild(iframe);
      }'''),
                'content_script_iframe.html': '''<!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
            <script type="text/javascript" src="content_script_iframe.js"></script>
          </head>
        </html>''',
                'content_script_iframe.js': JS('''function contentScriptIframe() {
    window.GET_MANIFEST = browser.runtime.getManifest.bind(null);

    let testGetManifest = window.GET_MANIFEST();

    let manifest = browser.runtime.getManifest();

    browser.runtime.sendMessage({
      name: "content-script-iframe-loaded",
      manifest,
      testGetManifest,
    });
  }'''),
            })
        extension.startup()
        page = self.open_tab('http://example.com/data/file_sample.html')
        extension.await_message('content-script-iframe-loaded')
        self.assertEqual(page.eval('frames.length'), 1, 'content script enabled iframe found')
        self.browser.close_target(page)
        extension.unload()
