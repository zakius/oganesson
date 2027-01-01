"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_exporthelpers.js.

The script needs Firefox's cloneInto, createObjectIn and exportFunction
(dubna#100)."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import data_routes, start_with_error_reports


class ContentScriptExportHelpersTest(FirefoxTest):
    hosts = ('example.com',)
    routes = data_routes('file_sample.html')

    def test_contentscript_export_helpers(self):
        url = 'http://example.com/data/file_sample.html'
        extension = self.load_extension(
            manifest={'content_scripts': [{
                'js': ['contentscript.js'],
                'matches': [url],
                'run_at': 'document_start',
            }]},
            files={'contentscript.js': JS('''function contentScript() {
    browser.test.assertTrue(typeof cloneInto === "function");
    browser.test.assertTrue(typeof createObjectIn === "function");
    browser.test.assertTrue(typeof exportFunction === "function");

    /* globals exportFunction, precisePi, reportPi */
    let value = 3.14;
    exportFunction(() => value, window, { defineAs: "precisePi" });

    browser.test.assertEq(
      "undefined",
      typeof precisePi,
      "exportFunction should export to the page's scope only"
    );

    browser.test.assertEq(
      "undefined",
      typeof window.precisePi,
      "exportFunction should export to the page's scope only"
    );

    let results = [];
    exportFunction(pi => results.push(pi), window, { defineAs: "reportPi" });

    let s = document.createElement("script");
    s.textContent = `(${function () {
      let result1 = "unknown 1";
      let result2 = "unknown 2";
      try {
        result1 = precisePi();
      } catch (e) {
        result1 = "err:" + e;
      }
      try {
        result2 = window.precisePi();
      } catch (e) {
        result2 = "err:" + e;
      }
      reportPi(result1);
      reportPi(result2);
    }})();`;

    document.documentElement.appendChild(s);
    // Inline script ought to run synchronously.

    browser.test.assertEq(
      3.14,
      results[0],
      "exportFunction on window should define a global function"
    );
    browser.test.assertEq(
      3.14,
      results[1],
      "exportFunction on window should export a property to window."
    );

    browser.test.assertEq(
      2,
      results.length,
      "Expecting the number of results to match the number of method calls"
    );

    browser.test.notifyPass("export helper test completed");
  }''')})
        start_with_error_reports(extension, 'contentscript.js')
        page = self.open_tab(url)
        extension.await_finish('export helper test completed')
        self.browser.close_target(page)
        extension.unload()
