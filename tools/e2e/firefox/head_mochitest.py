"""Firefox's mochitest server and the pages in
toolkit/components/extensions/test/mochitest/ that the ports load. Only what a
port runs is here.

Mochitest serves its test domains over HTTP and HTTPS. Here each host has a
local HTTP server (`server`) and a local HTTPS one (`https`), with
--ignore-certificate-errors for its own certificate, and both serve the same
pages. Mochitest runs a test's own page in a frame of its runner's page on
http://mochi.test:8888/, and the add-ons of many tests look for these frames
in the active tab: MochitestTest opens a tab like it for each test (`tab`).
"""

import base64
import hashlib
import subprocess
import tempfile
import time
from pathlib import Path

from extension_test_utils import FirefoxTest
from harness import Server
from test_browser_traffic import certificate

DIR = '/tests/toolkit/components/extensions/test/mochitest'
RUNNER = f'http://mochi.test:8888{DIR}/runner.html'
HTML = {'Content-Type': 'text/html'}
# Firefox's permissions for mochitest's own pages.
MOCHITEST_HOST_PERMISSIONS = [
    '*://mochi.test/',
    '*://mochi.xorigin-test/',
    '*://test1.example.com/',
]


def slowed_document(iframe=''):
    """file_slowed_document.sjs: a page whose end, with `iframe` in it, comes
    after two seconds."""
    def body():
        yield b'<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><title></title></head><body>'
        time.sleep(2)
        yield f'{iframe}</body></html>'.encode()
    return lambda headers: (200, {**HTML, 'Cache-Control': 'no-cache'}, body())


PAGES = {
    'file_contains_iframe.html': f'''<!DOCTYPE HTML>
<html>
<head>
<meta charset="utf-8">
<title>file contains iframe</title>
</head>
<body>

<iframe src="//example.org{DIR}/file_contains_img.html">
</iframe>

</body>
</html>
''',
    'file_contains_img.html': '''<!DOCTYPE HTML>
<html>
<head>
<meta charset="utf-8">
<title>file contains img</title>
</head>
<body>

<img src="file_image_good.png"/>

</body>
</html>
''',
    'file_sample.html': '''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
<title>file sample</title>
</head>
<body>

<div id="test">Sample text</div>

</body>
</html>
''',
    'file_simple_inline_script.html': '''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="script-src 'nonce-myNonce'">
<title>file simple inline script</title>
</head>
<body>

<script nonce="myNonce">
"use strict";
// This file defines a global variable that tests can use to confirm that the
// script they are running is running in the context of the page.

var varInPage = "varInPage"; // eslint-disable-line no-unused-vars
</script>

</body>
</html>
''',
    'file_webNavigation_manualSubframe.html': '''<!DOCTYPE HTML>

<html>
<body>

<iframe src="file_webNavigation_manualSubframe_page1.html" width="200" height="200"></iframe>

<form>
</form>

</body>
</html>
''',
    'file_webNavigation_manualSubframe_page1.html': '''<!DOCTYPE html>

<html>
  <body>
    <h1>page1</h1>
    <a href="file_webNavigation_manualSubframe_page2.html">page2</a>
  </body>
</html>
''',
    'file_with_about_blank.html': '''<!doctype html>
<html>
<head>
  <meta charset="utf-8">
</head>
<body>
  <iframe id="a_b" src="about:blank"></iframe>
  <iframe srcdoc="galactica actual" src="adama"></iframe>
</body>
</html>
''',
    'file_with_iframe_sandbox.html': '''<!DOCTYPE html>
<!--
frame hierarchy:
- http://mochi.test:8888, https://mochi.test:8888, etc. (this page).
 - about:srcdoc (sandbox)
   - data:text/html,<iframe sandbox></iframe>
     - about:blank
-->
<iframe sandbox srcdoc="
  <iframe src=&quot;data:text/html,<iframe sandbox></iframe>&quot;></iframe>
"></iframe>
''',
    'file_with_same_origin_frame.html': '''<!DOCTYPE HTML>
<meta charset="utf-8">

Load a same-origin iframe (http://mochi.test:8888, https://mochi.test/, http://mochi.xorigin-test:8888, etc.).<br>
<iframe src="file_sample.html"></iframe>
''',
}


def public_key_hash(certificate_file):
    """What --ignore-certificate-errors-spki-list takes for a certificate."""
    key = subprocess.run(['openssl', 'x509', '-in', certificate_file, '-pubkey', '-noout'],
                         check=True, capture_output=True).stdout
    der = subprocess.run(['openssl', 'pkey', '-pubin', '-outform', 'der'],
                         input=key, check=True, capture_output=True).stdout
    return base64.b64encode(hashlib.sha256(der).digest()).decode()


class MochitestTest(FirefoxTest):
    https_hosts = ('example.com', 'example.net', 'example.org', 'test1.example.com')
    # The first rule that matches a host counts, and one without a port
    # matches every port: `hosts` names port 80, and host_rules port 443.
    hosts = ('mochi.test', *(f'{host}:80' for host in https_hosts))
    # Whether the browser takes the HTTPS server's certificate for a valid one,
    # as mochitest's is, which HSTS needs. Otherwise it only goes on after the
    # certificate's error.
    valid_certificate = False
    # What the test's own page has in its body.
    body = ''

    @classmethod
    def setUpClass(cls):
        cls.routes = {
            '/': (200, HTML, b'<!DOCTYPE html><title>mochitest</title>'),
            **{f'{DIR}/{name}': (200, HTML, page.encode()) for name, page in PAGES.items()},
            f'{DIR}/file_sample.txt':
                (200, {'Content-Type': 'text/plain', 'Access-Control-Allow-Origin': '*'}, b'Sample'),
            f'{DIR}/file_slowed_document.sjs': slowed_document(
                '<iframe src="file_slowed_document_frame.sjs"></iframe>'),
            f'{DIR}/file_slowed_document_frame.sjs': slowed_document(),
            # No favicon: an add-on's webRequest listeners would see its request.
            f'{DIR}/runner.html': (200, HTML, b'<!DOCTYPE html><title>mochitest runner</title>'
                                              b'<link rel="icon" href="data:,">'
                                              b'<iframe src="test.html"></iframe>'),
            f'{DIR}/test.html':
                (200, HTML, f'<!DOCTYPE html><title>test</title><body>{cls.body}</body>'.encode()),
            **cls.routes,
        }
        folder = Path(tempfile.mkdtemp(prefix='oganesson-mochitest-'))
        cls.certificate_file, key_file = certificate(folder, 'example.com')
        cls.https = Server(cls.routes, tls=(cls.certificate_file, key_file))
        cls.host_rules = tuple(f'MAP {host}:443 127.0.0.1:{cls.https.port}'
                               for host in cls.https_hosts)
        ignore = '--ignore-certificate-errors'
        if cls.valid_certificate:
            ignore += f'-spki-list={public_key_hash(cls.certificate_file)}'
        cls.browser_args = (*cls.browser_args, ignore)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.https.stop()

    def setUp(self):
        super().setUp()
        self.tab = self.open_tab(RUNNER)
        self.addCleanup(self.browser.close_target, self.tab)

    def click_browser_action(self, extension, page):
        """AppTestDelegate.clickBrowserAction(): a real click on the add-on's
        toolbar button while `page`'s tab is the active one. The button is
        pinned from a tab of its own (Browser.toolbar_button())."""
        button = self.browser.toolbar_button(extension.id)
        page.call('Page.bringToFront')
        self.browser.click_view(button)
