"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_xorigin_frame.js.

The add-on's code is Firefox's, as it is. A frame in a process of its own is a
DevTools target of its own. DevTools has no frameId of the extension APIs, so
the test only checks that it isn't the top frame's."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import data_routes


class ContentScriptXoriginFrameTest(FirefoxTest):
    hosts = ('example.net', 'example.org')
    routes = data_routes('file_with_xorigin_frame.html', 'file_iframe.html')

    def test_process_switch_cross_origin_frame(self):
        extension = self.load_extension(
            manifest={'content_scripts': [{
                'matches': ['http://example.org/*/file_iframe.html'],
                'all_frames': True,
                'js': ['cs.js'],
            }]},
            files={'cs.js': JS('''() => {
        browser.test.assertEq(
          location.href,
          "http://example.org/data/file_iframe.html",
          "url is ok"
        );

        // frameId is the BrowsingContext ID in practice.
        let frameId = browser.runtime.getFrameId(window);
        browser.test.sendMessage("content-script-loaded", frameId);
      }''')})
        extension.startup()
        page = self.open_tab('http://example.net/data/file_with_xorigin_frame.html')
        self.assertGreater(extension.await_message('content-script-loaded'), 0)
        frames = [target['url'] for target in self.browser.targets() if target['type'] == 'iframe']
        self.assertEqual(frames, ['http://example.org/data/file_iframe.html'],
                         'the frame has a process of its own')
        self.browser.close_target(page)
        extension.unload()
