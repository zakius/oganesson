"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_slow_frame.js.

The add-on's code is Firefox's, as it is. Left out:
- The list of pending injections, which Firefox's test collects inside
  ExtensionProcessScript.
- test_frame_unload_before_execute: an add-on that starts while a frame loads
  runs its scripts in the frame's initial about:blank. The browser never runs
  a content script there.
The page touches its frame's window with a property that Chromium has, in
place of Firefox's dump().
"""

import time

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import HTML, html

FRAME = 'http://example.com/slow_frame.html'


def slow_frame(headers):
    # Wait for a bit to make sure that any other pending content script tasks,
    # if any, have had a chance to execute.
    time.sleep(0.5)
    return (200, {**HTML, 'Cache-Control': 'no-cache'}, b'Response of slow_frame')


class ContentScriptSlowFrameTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/empty': html(''),
        '/parser_inserted.html': html('<iframe src="/slow_frame.html"></iframe>'),
        '/js_inserted.html': html('''<body><script>
    let f = document.createElement("iframe");
    f.src = "/slow_frame.html";
    document.body.append(f);
    // Reach into the frame's content window, in case it could potentially
    // affect the initialization of the JS execution context there.
    f.contentWindow.touched = "sync";
    // Although not strictly necessary, do it again async.
    setTimeout(() => { f.contentWindow.touched = "async"; }, 100);
  </script>'''),
        '/slow_frame.html': slow_frame,
    }

    def load_content_scripts(self, path):
        run_ats = ('document_start', 'document_end', 'document_idle')
        extension = self.load_extension(
            manifest={'content_scripts': [{
                'js': [f'{run_at}.js'],
                'run_at': run_at,
                'match_about_blank': True,
                'all_frames': True,
                'matches': ['*://example.com/*'],
            } for run_at in run_ats]},
            files={
                'document_start.js': JS('''() => {
        if (top !== window) {
          browser.test.sendMessage("got_frame", "document_start", document.URL);
        }
      }'''),
                'document_end.js': JS('''() => {
        if (top !== window) {
          browser.test.sendMessage("got_frame", "document_end", document.URL);
        }
      }'''),
                'document_idle.js': JS('''() => {
        if (top !== window) {
          browser.test.sendMessage("got_frame", "document_idle", document.URL);
        } else {
          browser.test.sendMessage("contentscript_in_top");
        }
      }'''),
            })
        seen = []
        extension.on_message('got_frame', lambda run_at, url: seen.append((run_at, url)))
        extension.startup()
        page = self.open_tab('http://example.com/empty')
        extension.await_message('contentscript_in_top')
        self.load_url(page, f'http://example.com{path}')
        extension.await_message('contentscript_in_top')
        self.wait_reports(lambda: ('document_idle', FRAME) in seen, 'the last content script')
        self.assertEqual(seen, [(run_at, FRAME) for run_at in run_ats],
                         'Expected content scripts in frames')
        self.browser.close_target(page)
        extension.unload()

    def test_slow_frame_in_html(self):
        self.load_content_scripts('/parser_inserted.html')

    def test_slow_frame_inserted_via_javascript(self):
        self.load_content_scripts('/js_inserted.html')
