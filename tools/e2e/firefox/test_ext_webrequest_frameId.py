"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_webrequest_frameId.html.

The add-on's code is Firefox's, as it is, and so are the checks of each
request, in Python."""

import random
import urllib.parse

from extension_test_utils import JS
from firefox.head_mochitest import DIR, HTML
from firefox.head_webrequest import WebRequestTest

EXPECTED = {
    'file_simple_xhr.html': {
        'type': 'main_frame',
        'toplevel': True,
    },
    'file_image_good.png': {
        'type': 'image',
        'toplevel': True,
        'origin': 'file_simple_xhr.html',
    },
    'example.txt': {
        'type': 'xmlhttprequest',
        'toplevel': True,
        'origin': 'file_simple_xhr.html',
    },
    # sub frames will have the origin and first ancestor is the
    # parent document
    'file_simple_xhr_frame.html': {
        'type': 'sub_frame',
        'toplevelParent': True,
        'origin': 'file_simple_xhr.html',
        'parent': 'file_simple_xhr.html',
    },
    # a resource in a sub frame will have origin of the subframe,
    # but the ancestor chain starts with the parent document
    'xhr_resource': {
        'type': 'xmlhttprequest',
        'origin': 'file_simple_xhr_frame.html',
        'parent': 'file_simple_xhr.html',
    },
    'file_image_bad.png': {
        'type': 'image',
        'depth': 2,
        'origin': 'file_simple_xhr_frame.html',
        'parent': 'file_simple_xhr.html',
    },
    'file_simple_xhr_frame2.html': {
        'type': 'sub_frame',
        'depth': 2,
        'origin': 'file_simple_xhr_frame.html',
        'parent': 'file_simple_xhr_frame.html',
    },
    'file_image_redirect.png': {
        'type': 'image',
        'depth': 2,
        'origin': 'file_simple_xhr_frame2.html',
        'parent': 'file_simple_xhr_frame.html',
    },
    'xhr_resource_2': {
        'type': 'xmlhttprequest',
        'depth': 2,
        'origin': 'file_simple_xhr_frame2.html',
        'parent': 'file_simple_xhr_frame.html',
    },
    # This is loaded in a sandbox iframe.  originUrl is not available for that,
    # and requests within a sandboxed iframe will additionally have an empty
    # url on their immediate parent/ancestor.
    'file_simple_sandboxed_frame.html': {
        'type': 'sub_frame',
        'depth': 3,
        'parent': 'file_simple_xhr_frame2.html',
    },
    'xhr_sandboxed': {
        'type': 'xmlhttprequest',
        'sandboxed': True,
        'depth': 3,
        'parent': '',
    },
    'file_image_great.png': {
        'type': 'image',
        'sandboxed': True,
        'depth': 3,
        'parent': '',
    },
    'file_simple_sandboxed_subframe.html': {
        'type': 'sub_frame',
        'depth': 4,
        'parent': '',
    },
}


def file_name(url):
    return urllib.parse.urlparse(url).path.rsplit('/', 1)[-1]


class WebRequestFrameIdTest(WebRequestTest):
    routes = {
        f'{DIR}/file_simple_xhr.html': (200, HTML, b'''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
</head>
<body>

<script>
"use strict";

let req = new XMLHttpRequest();
req.open("GET", "https://example.org/example.txt");
req.send();
</script>
<img src="file_image_good.png"/>
<iframe src="file_simple_xhr_frame.html"/>
</body>
</html>
'''),
        f'{DIR}/file_simple_xhr_frame.html': (200, HTML, b'''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
</head>
<body>

<script>
"use strict";

let req = new XMLHttpRequest();
req.open("GET", "/xhr_resource");
req.send();
</script>
<img src="file_image_bad.png"/>
<iframe src="file_simple_xhr_frame2.html"/>
</body>
</html>
'''),
        f'{DIR}/file_simple_xhr_frame2.html': (200, HTML, b'''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
</head>
<body>

<script>
"use strict";

let req = new XMLHttpRequest();
req.open("GET", "/xhr_resource_2");
req.send();

let sandbox = document.createElement("iframe");
sandbox.setAttribute("sandbox", "allow-scripts");
sandbox.setAttribute("src", "file_simple_sandboxed_frame.html");
document.documentElement.appendChild(sandbox);
</script>
<img src="file_image_redirect.png"/>
</body>
</html>
'''),
        f'{DIR}/file_simple_sandboxed_frame.html': (200, HTML, b'''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
</head>
<body>

<script>
"use strict";

let req = new XMLHttpRequest();
req.open("GET", "/xhr_sandboxed");
req.send();

let sandbox = document.createElement("iframe");
sandbox.setAttribute("sandbox", "allow-scripts");
sandbox.setAttribute("src", "file_simple_sandboxed_subframe.html");
document.documentElement.appendChild(sandbox);
</script>
<img src="file_image_great.png"/>
</body>
</html>
'''),
        f'{DIR}/file_simple_sandboxed_subframe.html': (200, HTML, b'''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
</head>
<body>

</body>
</html>
'''),
    }

    def check_details(self, details, frames):
        name = file_name(details['url'])
        self.assertIn(name, EXPECTED, f'Should be expecting a request for {name}')
        expect = EXPECTED[name]
        ancestors = details['frameAncestors']
        self.is_(details['type'], expect['type'], f'{name}: type matches')
        if details['parentFrameId'] == -1:
            self.is_(len(ancestors), 0, f'{name}: no ancestors for main_frame requests')
        elif details['parentFrameId'] == 0:
            self.is_(len(ancestors), 1, f'{name}: one ancestor for sub_frame requests')
        else:
            self.assertGreater(len(ancestors), 1, name)
            self.is_(len(ancestors), expect['depth'],
                     f'{name}: have multiple ancestors for deep subframe requests')
        if details['parentFrameId'] > -1:
            if 'origin' in expect:
                self.assertIn(expect['origin'], details['originUrl'], 'origin url is correct')
            self.is_(ancestors[0]['frameId'], details['parentFrameId'],
                     f'{name}: first ancestor matches request.parentFrameId')
            self.assertIn(expect['parent'], ancestors[0]['url'], 'ancestor parent page correct')
            self.is_(ancestors[-1]['frameId'], 0, f'{name}: last ancestor is always zero')
            # All our tests should be somewhere within the frame that we set
            # topframe in the query string.  That frame will always be the
            # last ancestor.
            self.assertIn('topframe=true', ancestors[-1]['url'],
                          'last ancestor is always topframe')
        ids = (details['frameId'], details['parentFrameId'])
        if expect.get('toplevel'):
            self.is_(ids, (0, -1), f'{name}: at top level, without a parent')
        elif details['type'] == 'sub_frame':
            self.assertGreater(ids[0], 0, 'expect sub_frame to load into a new frame')
            if expect.get('toplevelParent'):
                self.is_(ids[1], 0, f'{name}: expect sub_frame to have top level parent')
                self.is_(len(ancestors), 1, f'{name}: one ancestor for top sub_frame request')
            else:
                self.assertGreater(ids[1], 0, 'expect sub_frame to have parent')
                self.assertGreater(len(ancestors), 1, 'sub_frame has ancestors')
            frames[name] = ids
        elif expect.get('sandboxed'):
            self.is_(details.get('documentUrl'), None,
                     f'{name}: null principal documentUrl for sandboxed request')
        else:
            self.is_(ids, frames[file_name(details['documentUrl'])],
                     f'{name}: expect load in subframe')
        return name

    def test_01_webRequest_main_frame(self):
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

    let tab;
    browser.tabs.onCreated.addListener(newTab => {
      browser.test.sendMessage("tab-created");
      tab = newTab;
    });

    browser.test.onMessage.addListener(msg => {
      if (msg === "close-tab") {
        browser.tabs.remove(tab.id);
        browser.test.sendMessage("tab-closed");
      }
    });
  }'''))
        extension.startup()

        self.in_page(
            f'addLink("file_simple_xhr.html?topframe=true&nocache={random.random()}").click()')

        remaining = set(EXPECTED)
        # The frameId and parentFrameId that each frame's page loads into.
        frames = {}
        while remaining:
            name = self.check_details(extension.await_message('onBeforeRequest'), frames)
            self.assertIn(name, remaining, 'Got only one request')
            remaining.remove(name)

        extension.await_message('tab-created')
        extension.send_message('close-tab')
        extension.await_message('tab-closed')
        extension.unload()
