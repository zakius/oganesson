"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_webrequest_worker_importscripts.html.

The add-on's code is Firefox's, as it is. Its page names an empty icon, so that
the tab requests no favicon."""

from extension_test_utils import JS
from firefox.head_mochitest import DIR, HTML
from firefox.head_webrequest import WebRequestTest

SCRIPT = {'Content-Type': 'text/javascript'}
WANT = ['worker_importscripts.js', 'file_simple_worker.js', 'file_sample.txt']


class WebRequestWorkerImportScriptsTest(WebRequestTest):
    routes = {
        f'{DIR}/file_worker_importscripts.html': (200, HTML, b'''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
<link rel="icon" href="data:,">
</head>
<body>
<iframe src="file_worker_importscripts_frame.html"></iframe>
</body>
</html>
'''),
        f'{DIR}/file_worker_importscripts_frame.html': (200, HTML, b'''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
</head>
<body>
<script type="application/javascript">
"use strict";
new Worker("worker_importscripts.js");
</script>
</body>
</html>
'''),
        f'{DIR}/worker_importscripts.js': (200, SCRIPT, b'''"use strict";

/* global importScripts */

importScripts("file_simple_worker.js");
fetch("file_sample.txt");
'''),
        f'{DIR}/file_simple_worker.js': (200, SCRIPT, b'''"use strict";

self.onmessage = async message => {
  await fetch(message.data);
  self.close();
};

self.postMessage("loaded");
'''),
    }

    # Regression test for bug 2048884. webRequest events for importScripts()
    # in a Worker should be attributed to the frame hosting the worker.
    def test_01_worker_importscripts_frameId(self):
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', '<all_urls>']},
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        details => browser.test.sendMessage("request", details),
        { urls: ["<all_urls>"] }
      );
    }'''))
        extension.startup()

        tab = self.open_tab(f'http://mochi.test:8888{DIR}/file_worker_importscripts.html')

        # The worker is created by the iframe, so its main script, its
        # importScripts() and its fetch() must all report the iframe's frameId.
        seen = {}
        while any(file not in seen for file in WANT):
            details = extension.await_message('request')
            seen[details['url'].rsplit('/', 1)[-1]] = details

        frame_id = seen['worker_importscripts.js']['frameId']
        self.assertGreater(frame_id, 0, 'worker main script is attributed to the iframe')
        for file in WANT:
            self.is_(seen[file]['frameId'], frame_id, f'{file} is attributed to the iframe')

        self.browser.close_target(tab)
        extension.unload()
