"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_xrays.js.

Firefox's named property access needs Xrays and wrappedJSObject.
Its sandbox also inherits DOM constructors from the window and calls
the page's eval through window.eval (dubna#100)."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import data_routes, start_with_error_reports


class ContentScriptXraysTest(FirefoxTest):
    routes = data_routes('file_sample.html')

    def test_contentscript_xrays(self):
        extension = self.load_extension(
            manifest={'content_scripts': [{
                'matches': ['http://*/*/file_sample.html'],
                'js': ['content_script.js'],
            }]},
            files={'content_script.js': JS('''async function contentScript() {
    let unwrapped = window.wrappedJSObject;

    browser.test.assertEq(
      "undefined",
      typeof test,
      "Should not have named X-ray property access"
    );
    browser.test.assertEq(
      undefined,
      window.test,
      "Should not have named X-ray property access"
    );
    browser.test.assertEq(
      "object",
      typeof unwrapped.test,
      "Should always have non-X-ray named property access"
    );

    browser.test.notifyPass("contentScriptXrays");
  }''')})
        start_with_error_reports(extension, 'content_script.js')
        page = self.open_tab(self.server.url('/data/file_sample.html', 'localhost'))
        extension.await_finish('contentScriptXrays')
        self.browser.close_target(page)
        extension.unload()

    def test_dom_constructor_and_legacy_factory(self):
        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
                'content_scripts': [{
                    'matches': ['http://*/*/file_sample.html'],
                    'js': ['xray_test.js'],
                }],
            },
            files={'xray_test.js': JS('''function () {
        // The properties of the content window are inherit by the global,
        // but can be shadowed by globals of the sandbox itself.
        // Double-check that the sandbox does not have its own globals.
        browser.test.assertFalse(
          Object.hasOwn(globalThis, "XMLHttpRequest"),
          "XMLHttpRequest is not a sandbox global"
        );
        browser.test.assertFalse(
          Object.hasOwn(globalThis, "URL"),
          "URL is not a sandbox global"
        );
        browser.test.assertFalse(
          Object.hasOwn(globalThis, "Option"),
          "Option is not a sandbox global"
        );

        // Constructor function.
        browser.test.assertEq(
          XMLHttpRequest.name,
          "XMLHttpRequest",
          "XMLHttpRequest constructor's name property returns the correct value"
        );
        browser.test.assertEq(
          XMLHttpRequest.length,
          0,
          "XMLHttpRequest constructor's length property returns the correct value"
        );

        // Constructor function with the length being non-zero.
        browser.test.assertEq(
          URL.name,
          "URL",
          "URL constructor's name property returns the correct value"
        );
        browser.test.assertEq(
          URL.length,
          1,
          "URL constructor's length property returns the correct value"
        );

        // Legacy factory function.
        browser.test.assertEq(
          Option.name,
          "Option",
          "Options function's name property returns the correct value"
        );
        browser.test.assertEq(
          Option.length,
          0,
          "Options function's length property returns the correct value"
        );

        // Use eval in order to emulate the modification on the content side.
        // eslint-disable-next-line no-eval
        window.eval(`
Object.defineProperty(XMLHttpRequest, "name", { value: "A" });
Object.defineProperty(XMLHttpRequest, "length", { value: 9 });
Object.defineProperty(URL, "name", { value: "B" });
Object.defineProperty(URL, "length", { value: 8 });
Object.defineProperty(Option, "name", { value: "C" });
Object.defineProperty(Option, "length", { value: 7 });
`);

        // Modifications on the content side are visible to the content itself.
        // Use eval in order to emulate the access on the content side.
        browser.test.assertEq(
          // eslint-disable-next-line no-eval
          window.eval(`XMLHttpRequest.name`),
          "A",
          "XMLHttpRequest constructor's name property returns the modified value in content"
        );
        browser.test.assertEq(
          // eslint-disable-next-line no-eval
          window.eval(`XMLHttpRequest.length`),
          9,
          "XMLHttpRequest constructor's length property returns the modified value in content"
        );
        browser.test.assertEq(
          // eslint-disable-next-line no-eval
          window.eval(`URL.name`),
          "B",
          "URL constructor's name property returns the modified value in content"
        );
        browser.test.assertEq(
          // eslint-disable-next-line no-eval
          window.eval(`URL.length`),
          8,
          "URL constructor's length property returns the modified value in content"
        );
        browser.test.assertEq(
          // eslint-disable-next-line no-eval
          window.eval(`Option.name`),
          "C",
          "Option function's name property returns the modified value in content"
        );
        browser.test.assertEq(
          // eslint-disable-next-line no-eval
          window.eval(`Option.length`),
          7,
          "Option function's length property returns the modified value in content"
        );

        // Xray can see the original value.
        browser.test.assertEq(
          XMLHttpRequest.name,
          "XMLHttpRequest",
          "XMLHttpRequest constructor's name property returns the unmodified value"
        );
        browser.test.assertEq(
          XMLHttpRequest.length,
          0,
          "XMLHttpRequest constructor's length property returns the unmodified value"
        );
        browser.test.assertEq(
          URL.name,
          "URL",
          "URL constructor's name property returns the unmodified value"
        );
        browser.test.assertEq(
          URL.length,
          1,
          "URL constructor's length property returns the unmodified value"
        );
        browser.test.assertEq(
          Option.name,
          "Option",
          "Option function's name property returns the unmodified value"
        );
        browser.test.assertEq(
          Option.length,
          0,
          "Option function's length property returns the unmodified value"
        );

        browser.test.sendMessage("finished");
      }''')})
        start_with_error_reports(extension, 'xray_test.js')
        page = self.open_tab(self.server.url('/data/file_sample.html', 'localhost'))
        extension.await_message('finished')
        self.browser.close_target(page)
        extension.unload()
