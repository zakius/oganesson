"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_window_postMessage.html.

The add-on's code is Firefox's, as it is. The test's page, which makes the
frames and talks to them, is a tab on mochitest's server."""

import json

from extension_test_utils import JS
from firefox.head_mochitest import DIR, MochitestTest

BACKGROUND = JS(r'''function background() {
  browser.test.sendMessage("iframe-url", browser.runtime.getURL("iframe.html"));
}''')

CONTENT_SCRIPT = JS(r'''function() {
  window.addEventListener("message", event => {
    if (event.data == "ping") {
      event.source.postMessage({pong: location.href},
                               event.origin);
    }
  });
}''')

IFRAME_HTML = '''<!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
            <script src="content_script.js"></script>
          </head>
        </html>'''

CREATE_IFRAME = '''url => {
  let iframe = document.createElement("iframe");
  return new Promise(resolve => {
    iframe.src = url;
    iframe.onload = resolve;
    document.body.appendChild(iframe);
  }).then(() => {
    return iframe;
  });
}'''

AWAIT_MESSAGE = '''() => {
  return new Promise(resolve => {
    let listener = event => {
      if (event.data.pong) {
        window.removeEventListener("message", listener);
        resolve(event.data);
      }
    };
    window.addEventListener("message", listener);
  });
}'''


class WindowPostMessageTest(MochitestTest):

    def test_01_postMessage(self):
        extension = self.load_extension(
            manifest={
                'content_scripts': [{
                    'matches': ['http://mochi.test/*/file_sample.html'],
                    'js': ['content_script.js'],
                    'run_at': 'document_start',
                    'all_frames': True,
                }],

                'web_accessible_resources': ['iframe.html'],
            },
            background=BACKGROUND,
            files={
                'content_script.js': CONTENT_SCRIPT,
                'iframe.html': IFRAME_HTML,
            })
        extension.startup()

        iframe_url = extension.await_message('iframe-url')
        test_url = f'http://mochi.test:8888{DIR}/file_sample.html'

        # The web page addresses the exposed frame by its real URL. Only
        # the add-on sees its own moz-extension: address in the reply.
        for url, expected in ((f'chrome-extension://{extension.id}/iframe.html', iframe_url),
                              (test_url, test_url)):
            pong = self.tab.eval(f'''(async () => {{
                const url = {json.dumps(url)};
                const iframe = await ({CREATE_IFRAME})(url);
                iframe.contentWindow.postMessage("ping", url);
                const pong = await ({AWAIT_MESSAGE})();
                iframe.remove();
                return pong.pong;
            }})()''')
            self.is_(pong, expected, 'Got expected pong')

        extension.unload()
