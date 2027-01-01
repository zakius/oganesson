"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_csp.js.

The content scripts' functions are Firefox's, as they are. Left out:
- Each case that uses the page's own eval or Function through window.eval or
  window.wrappedJSObject (dubna#100).
- The reports of the page's CSP.
- That upgrade-insecure-requests of the page leaves a Manifest V2 content
  script's fetch and WebSocket alone: Chromium upgrades them in every version.

A blocked content.fetch rejects with Chromium's text.

The add-on that sees the WebSocket's request doesn't cancel it: Chromium gives
webRequestBlocking to no Manifest V3 add-on. The connection fails by itself.
"""

import json

from extension_test_utils import FirefoxTest
from firefox.head_contentscript import html

DEFAULT_CSP = "default-src 'self' 'report-sample'; script-src 'self' 'report-sample';"
IMAGE = 'http://example.com/data/file_image_good.svg'
SCRIPT = 'http://example.com/data/file_script_good.js'

TEST_IMAGE = '''function testImage(data = {}) {
  return new Promise(resolve => {
    let img = window.document.getElementById("testimg");
    img.onload = () => resolve(true);
    img.onerror = () => {
      browser.test.log(`img error: ${img.src}`);
      resolve(false);
    };
    img.src = data.image_url;
  });
}'''
TEST_FETCH = '''function testFetch(data = {}) {
  let f = data.content ? content.fetch : fetch;
  return f(data.url)
    .then(() => true)
    .catch(e => {
      browser.test.assertEq(
        e.message,
        "NetworkError when attempting to fetch resource.",
        "expected fetch failure"
      );
      return false;
    });
}'''
TEST_EVAL = '''async function testEval(data = {}) {
  try {
    // eslint-disable-next-line no-eval
    let ev = data.content ? window.eval : eval;
    return ev("true");
  } catch (e) {
    return false;
  }
}'''
TEST_FUNCTION = '''async function testFunction(data = {}) {
  try {
    // eslint-disable-next-line no-eval
    let fn = data.content ? window.Function : Function;
    let sum = new fn("a", "b", "return a + b");
    return sum(1, 1);
  } catch (e) {
    return 0;
  }
}'''
TEST_SCRIPT_TAG = '''function testScriptTag(data) {
  return new Promise(resolve => {
    let script = document.createElement("script");
    script.src = data.url;
    script.onload = () => {
      resolve(true);
    };
    script.onerror = () => {
      resolve(false);
    };
    document.body.appendChild(script);
  });
}'''
TEST_HTTP_REQUEST_UPGRADED = '''async function testHttpRequestUpgraded(data = {}) {
  let f = data.content ? content.fetch : fetch;
  return f(data.url)
    .then(() => "http:")
    .catch(() => "https:");
}'''
TEST_WEB_SOCKET_UPGRADED = '''async function testWebSocketUpgraded(data = {}) {
  let ws = data.content ? content.WebSocket : WebSocket;
  new ws(data.url);
}'''
WEB_SOCKET_LISTENER = '''function webSocketUpgradeListenerBackground() {
  // Catch websocket requests and send the protocol back to be asserted.
  browser.webRequest.onBeforeRequest.addListener(
    details => {
      // Send the protocol back as test result.
      // This will either be "wss:", "ws:"
      browser.test.sendMessage("result", new URL(details.url).protocol);
    },
    { urls: ["wss://example.com/*", "ws://example.com/*"] }
  );
}'''


class ContentScriptCspTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/data/file_image_good.svg':
            (200, {'Content-Type': 'image/svg+xml'},
             b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'),
        '/data/file_script_good.js': (200, {'Content-Type': 'text/javascript'}, b'window.success = 1;'),
    }

    def run_csp_test(self, page_csp, script, expect, version=2, data=None, background='() => {}'):
        status, headers, body = html('<!DOCTYPE html><html lang="en"><body><img id="testimg"></body></html>')
        self.server.routes['/plain.html'] = (
            status, {**headers, 'Content-Security-Policy': page_csp}, body)
        extension = self.load_extension(
            manifest={
                'manifest_version': version,
                'content_scripts': [{
                    'matches': ['http://*/plain.html'],
                    'run_at': 'document_idle',
                    'js': ['content_script.js'],
                }],
                'permissions': ['webRequest', 'webRequestBlocking'],
                'host_permissions': ['<all_urls>'],
                'background': {'scripts': ['background.js']},
            },
            files={
                'content_script.js': f'''
      ({script})({json.dumps(data or {})}).then(result => {{
        if(result !== undefined) {{
          browser.test.sendMessage("result", result);
        }}
      }});
      ''',
                'background.js': f'({background})()',
            })
        extension.startup()
        page = self.open_tab('http://example.com/plain.html')
        self.assertEqual(extension.await_message('result'), expect)
        extension.unload()
        self.browser.close_target(page)

    def test_image_uses_extension_csp(self):
        self.run_csp_test(f"{DEFAULT_CSP} img-src 'none';", TEST_IMAGE, True, data={'image_url': IMAGE})

    def test_fetch_uses_extension_csp(self):
        self.run_csp_test(f"{DEFAULT_CSP} connect-src 'none';", TEST_FETCH, True, data={'url': IMAGE})

    def test_content_fetch_uses_page_csp(self):
        script = TEST_FETCH.replace('NetworkError when attempting to fetch resource.', 'Failed to fetch')
        self.run_csp_test(f"{DEFAULT_CSP} connect-src 'none';", script, False,
                          data={'content': True, 'url': IMAGE})

    def test_eval_allowed_by_v2_csp(self):
        self.run_csp_test("script-src 'self' 'unsafe-eval';", TEST_EVAL, True)

    def test_eval_disallowed_by_v3_csp(self):
        self.run_csp_test("script-src 'self' 'unsafe-eval';", TEST_EVAL, False, version=3)

    def test_function_uses_v3_csp(self):
        self.run_csp_test("default-src 'self'; script-src 'self' 'unsafe-eval';", TEST_FUNCTION, 0,
                          version=3)

    def test_remote_script_passes_in_v2(self):
        self.run_csp_test('script-src http://example.com:*;', TEST_SCRIPT_TAG, True,
                          data={'url': SCRIPT})

    def test_remote_script_fails_in_v3(self):
        self.run_csp_test('script-src http://example.com:*;', TEST_SCRIPT_TAG, False, version=3,
                          data={'url': SCRIPT})

    def test_content_web_socket_upgraded(self):
        self.run_csp_test('upgrade-insecure-requests;', TEST_WEB_SOCKET_UPGRADED, 'wss:',
                          data={'content': True, 'url': 'ws://example.com/ws_dummy'},
                          background=WEB_SOCKET_LISTENER)

    def test_content_http_request_upgraded(self):
        self.run_csp_test('upgrade-insecure-requests;', TEST_HTTP_REQUEST_UPGRADED, 'https:',
                          data={'content': True, 'url': 'http://example.com/plain.html'})

    def test_web_socket_upgraded_in_v3(self):
        self.run_csp_test('upgrade-insecure-requests;', TEST_WEB_SOCKET_UPGRADED, 'wss:', version=3,
                          data={'url': 'ws://example.com/ws_dummy'}, background=WEB_SOCKET_LISTENER)

    def test_http_request_upgraded_in_v3(self):
        self.run_csp_test('upgrade-insecure-requests;', TEST_HTTP_REQUEST_UPGRADED, 'https:', version=3,
                          data={'url': 'http://example.com/plain.html'})
