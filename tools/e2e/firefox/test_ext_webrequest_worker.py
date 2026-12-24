"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_webrequest_worker.html.

The add-on's code is Firefox's, without the tab that it closes: the port opens
and closes the tab itself. So the page's own request has no originUrl to check.
The page has no dump(), which only Gecko has, and names an empty icon, so that
the tab requests no favicon.

Left out, a difference of Chromium's: a shared worker's script is requested for
the page that starts the worker, so its tabId and frameId are that page's.
Firefox gives -1. Its later requests have -1 in both.

Port: documentUrl of a worker's request is the worker's script too, as in
Firefox."""

from extension_test_utils import JS
from firefox.head_mochitest import DIR, HTML
from firefox.head_webrequest import WebRequestTest

SCRIPT = {'Content-Type': 'text/javascript'}
TEXT = {'Content-Type': 'text/plain'}

PAGE = 'file_simple_webrequest_worker.html?topframe=true'
FRAME = 'file_simple_iframe_worker.html'
# File: type, frame (0 the page's, 1 the iframe's, -1 none, None not checked),
# originUrl.
EXPECTED = {
    PAGE: ('main_frame', 0, None),
    FRAME: ('sub_frame', 1, PAGE),
    'file_simple_toplevel.txt': ('xmlhttprequest', 0, PAGE),
    'file_simple_iframe.txt': ('xmlhttprequest', 1, FRAME),
    'file_simple_worker.txt': ('xmlhttprequest', 0, 'file_simple_worker.js'),
    'file_simple_iframe_worker.txt': ('xmlhttprequest', 1, 'file_simple_worker.js?iniframe=true'),
    'file_simple_sharedworker.txt': ('xmlhttprequest', -1, 'file_simple_sharedworker.js'),
    'file_simple_iframe_sharedworker.txt':
        ('xmlhttprequest', -1, 'file_simple_sharedworker.js?iniframe=true'),
    'file_simple_worker.js': ('script', 0, PAGE),
    'file_simple_sharedworker.js': ('script', None, PAGE),
    'file_simple_worker.js?iniframe=true': ('script', 1, FRAME),
    'file_simple_sharedworker.js?iniframe=true': ('script', None, FRAME),
}


class WebRequestWorkerTest(WebRequestTest):
    routes = {
        f'{DIR}/file_simple_webrequest_worker.html': (200, HTML, b'''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
<link rel="icon" href="data:,">
</head>
<body>

<script type="application/javascript">
"use strict";

fetch("file_simple_toplevel.txt");
const worker = new Worker("file_simple_worker.js");
worker.onmessage = () => {
  worker.postMessage("file_simple_worker.txt");
}

const sharedworker = new SharedWorker("file_simple_sharedworker.js");
sharedworker.port.onmessage = () => {
  sharedworker.port.postMessage("file_simple_sharedworker.txt");
}
sharedworker.port.start();

</script>
<iframe src="file_simple_iframe_worker.html"></iframe>
</body>
</html>
'''),
        f'{DIR}/file_simple_iframe_worker.html': (200, HTML, b'''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
</head>
<body>

<script type="application/javascript">
"use strict";

fetch("file_simple_iframe.txt");
const worker = new Worker("file_simple_worker.js?iniframe=true");
worker.onmessage = () => {
  worker.postMessage("file_simple_iframe_worker.txt");
}

const sharedworker = new SharedWorker("file_simple_sharedworker.js?iniframe=true");
sharedworker.port.onmessage = () => {
  sharedworker.port.postMessage("file_simple_iframe_sharedworker.txt");
}
sharedworker.port.start();

</script>
</body>
</html>
'''),
        f'{DIR}/file_simple_worker.js': (200, SCRIPT, b'''"use strict";

self.onmessage = async message => {
  await fetch(message.data);
  self.close();
};

self.postMessage("loaded");
'''),
        f'{DIR}/file_simple_sharedworker.js': (200, SCRIPT, b'''"use strict";

self.onconnect = async evt => {
  const port = evt.ports[0];
  port.onmessage = async message => {
    await fetch(message.data);
    self.close();
  };
  port.start();
  port.postMessage("loaded");
};
'''),
        **{f'{DIR}/{name}': (200, TEXT, b'')
           for name in EXPECTED if name.endswith('.txt')},
    }

    def test_01_webRequest_worker(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['webRequest', 'webRequestBlocking', '<all_urls>', 'tabs'],
            },
            background=JS(r'''function background() {
    browser.webRequest.onBeforeRequest.addListener(details => {
      if (details.url.endsWith("/favicon.ico")) {
        // We don't care about favicon.ico in this test. It is hard to control
        // whether the request happens.
        browser.test.log(`Ignoring favicon request: ${details.url}`);
        return;
      }
      browser.test.sendMessage("onBeforeRequest", details);
    }, {urls: ["<all_urls>"]}, ["blocking"]);
  }'''))
        extension.startup()
        tab = self.open_tab(f'http://mochi.test:8888{DIR}/{PAGE}')

        seen = {}
        while EXPECTED.keys() - seen.keys():
            details = extension.await_message('onBeforeRequest')
            file = details['url'].rsplit('/', 1)[-1]
            self.assertIn(file, EXPECTED, f'Should be expecting a request for {file}')
            self.assertNotIn(file, seen, f'Got only one request for {file}')
            seen[file] = details

        tab_id = seen[PAGE]['tabId']
        self.assertGreater(tab_id, 0)
        for file, (kind, frame, origin) in EXPECTED.items():
            details = seen[file]
            with self.subTest(file=file):
                self.is_(details['type'], kind, 'type matches')
                if origin:
                    self.is_(details['originUrl'].rsplit('/', 1)[-1], origin,
                             'origin url is correct')
                if kind == 'xmlhttprequest':
                    self.is_(details['documentUrl'], details['originUrl'],
                             'documentUrl is the worker or page')
                if frame is None:
                    continue
                self.is_(details['tabId'], -1 if frame == -1 else tab_id, 'tabId matches')
                self.is_(details['parentFrameId'], 0 if frame == 1 else -1,
                         'parentFrameId matches')
                if frame == 1:
                    self.assertGreater(details['frameId'], 0, 'expect non-zero frameId')
                else:
                    self.is_(details['frameId'], frame, 'frameId matches')

        self.browser.close_target(tab)
        extension.unload()
