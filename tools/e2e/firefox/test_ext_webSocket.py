"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webSocket.js.

The add-on's code is Firefox's, but its listener isn't a blocking one, which
Manifest V3 doesn't have here. An add-on's origin is chrome-extension://.

Differences kept on purpose, where Chromium is stricter:
- A frame takes over upgrade-insecure-requests from the page around it, also
  an add-on's frame. In Firefox the page's policy doesn't reach that frame. So
  the page has the policy only in the content script's task, and the frames'
  tasks check the add-on's own policy.
- The page's policy upgrades a Manifest V2 content script's WebSocket too, and
  the request has the page's origin, where Firefox sends "null". That task is
  left out."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import html

FRAME_SCRIPT = JS('''async function testWebSocketInFrameUpgraded() {
  const frame = document.createElement("iframe");
  frame.src = browser.runtime.getURL("frame.html");
  document.documentElement.appendChild(frame);
}''')

BACKGROUND = JS('''function background() {
  browser.webRequest.onBeforeSendHeaders.addListener(
    details => {
      let header = details.requestHeaders.find(h => h.name === "Origin");
      browser.test.sendMessage("ws_request", {
        ws_scheme: new URL(details.url).protocol,
        originHeader: header?.value,
      });
    },
    { urls: ["wss://example.com/*", "ws://example.com/*"] },
    ["requestHeaders"]
  );
}''')


class WebSocketTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {}

    def check_web_socket(self, manifest_version, use_iframe, expect_upgrade, page_csp=None,
                         content_security_policy=None):
        """test_webSocket(): opens the WebSocket from the add-on's frame, or
        from its content script."""
        status, headers, body = html('<!DOCTYPE html><html></html>')
        if page_csp:
            headers = {**headers, 'Content-Security-Policy': page_csp}
        self.server.routes['/plain.html'] = (status, headers, body)
        manifest = {
            'manifest_version': manifest_version,
            'permissions': ['webRequest', 'webRequestBlocking'],
            'host_permissions': ['<all_urls>'],
            'granted_host_permissions': True,
            'web_accessible_resources':
                ['frame.html'] if manifest_version == 2
                else [{'resources': ['frame.html'], 'matches': ['*://example.com/*']}],
            'content_scripts': [{
                'matches': ['http://*/plain.html'],
                'run_at': 'document_idle',
                'js': ['content_script.js' if use_iframe else 'load_WebSocket.js'],
            }],
        }
        if content_security_policy:
            manifest['content_security_policy'] = content_security_policy
        extension = self.load_extension(
            manifest=manifest,
            background=BACKGROUND,
            files={
                'frame.html': '''
<html>
    <head>
        <meta charset="utf-8"/>
        <script src="load_WebSocket.js"></script>
    </head>
    <body>
    </body>
</html>''',
                'load_WebSocket.js': 'new WebSocket("ws://example.com/ws_dummy");',
                'content_script.js': FRAME_SCRIPT,
            })
        extension.startup()

        page = self.open_tab('http://example.com/plain.html')
        request = extension.await_message('ws_request')
        self.assertEqual(request, {
            'ws_scheme': 'wss:' if expect_upgrade else 'ws:',
            'originHeader': f'chrome-extension://{extension.id}' if use_iframe else 'http://example.com',
        })
        self.browser.close_target(page)
        extension.unload()

    def test_01_webSocket_upgrade_iframe_mv2(self):
        self.check_web_socket(2, use_iframe=True, expect_upgrade=False)

    # upgrade-insecure-requests, in Manifest V3's default policy, causes this
    # request to be upgraded in the iframe.
    def test_02_webSocket_upgrade_iframe_mv3(self):
        self.check_web_socket(3, use_iframe=True, expect_upgrade=True)

    # Test that removing upgrade-insecure-requests allows http request in the iframe.
    def test_03_webSocket_noupgrade_iframe_mv3(self):
        self.check_web_socket(3, use_iframe=True, expect_upgrade=False,
                              content_security_policy={'extension_pages': "script-src 'self'"})

    # Page CSP affects MV3 in the content script.
    def test_04_webSocket_upgrade_in_contentscript_mv3(self):
        self.check_web_socket(3, use_iframe=False, expect_upgrade=True,
                              page_csp='upgrade-insecure-requests;')
