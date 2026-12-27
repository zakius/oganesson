"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_content_security_policy.js.

The policies are Firefox's, and so is the code of the add-on's page and its
worker, which try what each policy allows: a script from 127.0.0.1, and in the
worker eval(), importScripts() and WebAssembly.

Left out: the text of the policies of the background page, the tab and a frame
in a web page, which the test reads from Gecko's document.cspJSON. Every
add-on here is loaded unpacked, as Firefox's temporarily installed ones.
"""

from extension_test_utils import JS, FirefoxTest

SCRIPT = {'Content-Type': 'application/javascript'}
TAB_SCRIPT = JS('''function tabScript() {
    const worker = new Worker("worker.js");
    worker.onmessage = event => {
      browser.test.sendMessage("worker-csp", event.data);
    };

    browser.test.sendMessage("localhost-csp", typeof y !== "undefined");

    worker.postMessage({});
  }''')
WORKER = '''function testWorker(port) {
    this.onmessage = () => {
      let importScriptsAllowed;
      let evalAllowed;
      let wasmAllowed;

      try {
        eval("let y = true;"); // eslint-disable-line no-eval
        evalAllowed = true;
      } catch (e) {
        evalAllowed = false;
      }

      try {
        new WebAssembly.Module(
          new Uint8Array([0, 0x61, 0x73, 0x6d, 0x1, 0, 0, 0])
        );
        wasmAllowed = true;
      } catch (e) {
        wasmAllowed = false;
      }

      try {
        // eslint-disable-next-line no-undef
        importScripts(`http://127.0.0.1:${port}/worker.js`);
        importScriptsAllowed = true;
      } catch (e) {
        importScriptsAllowed = false;
      }

      postMessage({ evalAllowed, importScriptsAllowed, wasmAllowed });
    };
  }'''
HASH = "'sha256-NjZhMDQ1YjQ1MjEwMmM1OWQ4NDBlYzA5N2Q1OWQ5NDY3ZTEzYTNmMzRmNjQ5NGU1MzlmZmQzMmMxYmIzNWYxOCAgLQo='"


class ContentSecurityPolicyTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/worker.js': (200, SCRIPT, b'let x = true;'),
        '/local.js': (200, SCRIPT, b'let y = true;'),
    }

    def check_policy(self, manifest_version, policy=None, *, worker_eval=False,
                     worker_import=False, worker_wasm=False, localhost=False):
        port = self.server.port
        manifest = {'manifest_version': manifest_version}
        if policy:
            manifest['content_security_policy'] = (
                policy if manifest_version == 2 else {'extension_pages': policy})
        extension = self.load_extension(manifest=manifest, files={
            'tab.html': f'''<html><head><meta charset="utf-8">
                   <script src="http://127.0.0.1:{port}/local.js"></script>
                   <script src="tab.js"></script>
                   </head><body></body></html>''',
            'tab.js': TAB_SCRIPT,
            'worker.js': JS(WORKER, str(port)),
        })
        extension.startup()

        page = self.open_tab(f'chrome-extension://{extension.id}/tab.html')
        self.is_(extension.await_message('localhost-csp'), localhost,
                 f'localhost allowed by {policy}')
        self.is_(extension.await_message('worker-csp'),
                 {'evalAllowed': worker_eval, 'importScriptsAllowed': worker_import,
                  'wasmAllowed': worker_wasm}, f'the worker with {policy}')
        self.browser.close_target(page)
        extension.unload()

    def test_csp(self):
        localhost = f"script-src 'self' http://127.0.0.1:{self.server.port}"
        self.check_policy(2, worker_wasm=True)
        self.check_policy(
            2, f"script-src 'self' https://*.example.com 'unsafe-eval' {HASH}",
            worker_eval=True, worker_wasm=True)
        self.check_policy(2, "script-src 'self'", worker_wasm=True)
        self.check_policy(2, localhost, worker_import=True, worker_wasm=True, localhost=True)
        self.check_policy(3, f"script-src 'self' {HASH}; worker-src 'self'")
        self.check_policy(3, "script-src 'self'; worker-src 'self'")
        self.check_policy(
            3, "script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' 'wasm-unsafe-eval'",
            worker_wasm=True)
        self.check_policy(3)
        self.check_policy(3, localhost, worker_import=True, localhost=True)
