"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_shared_array_buffer.js.

The content script is Firefox's, as it is. In Firefox only a privileged add-on
has SharedArrayBuffer in its own pages and workers; Chromium gives it to every
extension, so the port leaves out the two tests of that, and the content script
of a privileged add-on. The server is HTTPS, which isolation needs."""

from extension_test_utils import JS
from firefox import head

CONTENT_SCRIPT = JS(r'''() => {
  if (location.pathname === "/isolated_yes") {
    /* globals crossOriginIsolated */
    browser.test.assertTrue(crossOriginIsolated, "Is isolated");
    browser.test.assertEq(
      new window.SharedArrayBuffer(1).byteLength,
      1,
      "SharedArrayBuffer available in web page"
    );
  } else {
    browser.test.assertFalse(crossOriginIsolated, "Is not isolated");
    browser.test.assertEq(
      typeof window.SharedArrayBuffer,
      "undefined",
      "SharedArrayBuffer unavailable in web page"
    );
  }
  browser.test.assertEq(
    typeof window.SharedArrayBuffer,
    typeof SharedArrayBuffer,
    "SharedArrayBuffer availability is consistent with the window"
  );
  browser.test.sendMessage("done");
}''')


class SharedArrayBufferTest(head.HttpsTest):
    https_routes = {
        '/isolated_yes': (200, {
            'Content-Type': 'text/html',
            'Cross-Origin-Opener-Policy': 'same-origin',
            'Cross-Origin-Embedder-Policy': 'require-corp',
        }, b''),
        '/isolated_no': (200, {'Content-Type': 'text/html'}, b''),
    }

    def test_01_shared_array_buffer_content_script(self):
        extension = self.load_extension(
            manifest={
                'content_scripts': [
                    {
                        'js': ['contentscript.js'],
                        'matches': ['*://example.com/isolated_*'],
                    },
                ],
            },
            files={
                'contentscript.js': CONTENT_SCRIPT,
            })
        extension.startup()

        for path in ('/isolated_yes', '/isolated_no'):
            content_page = self.open_tab(f'https://example.com{path}')
            extension.await_message('done')
            self.browser.close_target(content_page)

        extension.unload()
