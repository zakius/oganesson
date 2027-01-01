"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_sync_xhr.js.

Hold the synchronous response until the server has written the
ordered page script. The frame reports through wrappedJSObject
(dubna#100)."""

import threading

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import html, start_with_error_reports


class SyncXHRTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/page.html': html('<!DOCTYPE html><head></head><body></body>')}

    def test_sync_xhr_in_frame_content_script(self):
        served = threading.Event()
        released = threading.Event()

        def script():
            yield b'window.scriptRan = true;'
            served.set()

        def sync_xhr():
            if served.wait(10):
                released.set()
                yield b'ok'

        self.routes['/script.js'] = (200, {'Content-Type': 'text/javascript',
                                           'Cache-Control': 'no-cache'}, script())
        self.routes['/sync_xhr'] = (200, {'Content-Type': 'text/plain',
                                          'Cache-Control': 'no-cache'}, sync_xhr())
        extension = self.load_extension(
            manifest={'content_scripts': [{
                'matches': ['*://example.com/*'],
                'match_about_blank': True,
                'all_frames': True,
                'run_at': 'document_start',
                'js': ['content.js'],
            }]},
            files={'content.js': JS('''function () {
        if (window === window.top) {
          return;
        }
        const xhr = new XMLHttpRequest();
        xhr.open("GET", "http://example.com/sync_xhr", false);
        xhr.send();
        window.wrappedJSObject.contentScriptRan = true;
        window.wrappedJSObject.scriptRanDuringXHR =
          !!window.top.wrappedJSObject.scriptRan;
      }''')})
        start_with_error_reports(extension, 'content.js')
        page = self.open_tab('http://example.com/page.html')
        result = page.eval('''(async () => {
    const win = window;
    const doc = win.document;

    const script = doc.createElement("script");
    script.src = "/script.js";
    // Script-inserted scripts are async by default; this queues it for in-order
    // execution instead, like the repro attached to bug 2077634.
    script.async = false;
    const scriptLoaded = new Promise(resolve => {
      script.onload = resolve;
    });
    doc.head.appendChild(script);

    const iframe = doc.createElement("iframe");
    // Runs content.js, including its sync XHR, before returning.
    doc.body.appendChild(iframe);

    const frameWin = iframe.contentWindow;
    const res = {
      contentScriptRan: !!frameWin.contentScriptRan,
      scriptRanDuringXHR: !!frameWin.scriptRanDuringXHR,
      scriptRanDuringInsertion: !!win.scriptRan,
    };
    await scriptLoaded;
    res.scriptRanEventually = !!win.scriptRan;
    return res;
  })()''')
        self.browser.close_target(page)
        self.read_reports()
        self.assertTrue(released.is_set(), 'XHR answered after script.js')
        self.assertEqual(result, {
            'contentScriptRan': True,
            'scriptRanDuringXHR': False,
            'scriptRanDuringInsertion': False,
            'scriptRanEventually': True,
        }, 'Page script runs only after the inserting script returns')
        extension.unload()
