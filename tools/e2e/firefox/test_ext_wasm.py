"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_wasm.js.

The add-ons' code is Firefox's, but for the text of the error, which is
V8's.

Left out: the text of the policy in the violation event, which is Chromium's
own, and in Manifest V2 the event itself: this browser lets the add-on's policy
run WebAssembly (dubna's firefox_csp.cc), so nothing violates it.
"""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS('''function background() {
  globalThis.onsecuritypolicyviolation = event => {
    browser.test.assertEq("wasm-eval", event.blockedURI, "blockedURI");
    if (browser.runtime.getManifest().version === 2) {
      // In MV2, wasm eval violations are advisory only, as a transition tool.
      browser.test.assertEq(event.disposition, "report", "MV2 disposition");
    } else {
      browser.test.assertEq(event.disposition, "enforce", "MV3 disposition");
    }
    browser.test.sendMessage("violated_csp", event.originalPolicy);
  };
  try {
    let wasm = new WebAssembly.Module(
      new Uint8Array([0, 0x61, 0x73, 0x6d, 0x1, 0, 0, 0])
    );
    browser.test.assertEq(wasm.toString(), "[object WebAssembly.Module]");
    browser.test.sendMessage("result", "allowed");
  } catch (e) {
    browser.test.sendMessage("result", "blocked");
  }
}''')


class WasmTest(FirefoxTest):

    def check_wasm(self, expected, manifest_version, policy=None):
        manifest = {'manifest_version': manifest_version}
        if policy:
            manifest['content_security_policy'] = policy
        extension = self.load_extension(background=BACKGROUND, manifest=manifest)
        extension.startup()
        self.is_(extension.await_message('result'), expected, f'WebAssembly with {manifest}')
        if expected == 'blocked':
            extension.await_message('violated_csp')
        extension.unload()

    def test_01_wasm_v2(self):
        self.check_wasm('allowed', 2)

    def test_02_wasm_v2_explicit(self):
        self.check_wasm('allowed', 2, "object-src; script-src 'self' 'wasm-unsafe-eval'")

    def test_03_wasm_v2_blocked_in_report_only_mode(self):
        self.check_wasm('allowed', 2, "object-src; script-src 'self'")

    def test_04_wasm_v3_blocked_by_default(self):
        self.check_wasm('blocked', 3)

    def test_05_wasm_v3_blocked_by_custom_csp(self):
        self.check_wasm('blocked', 3, {'extension_pages': "object-src; script-src 'self'"})

    def test_06_wasm_v3_allowed(self):
        self.check_wasm('allowed', 3, {
            'extension_pages': "script-src 'self' 'wasm-unsafe-eval'; object-src 'self'"})
