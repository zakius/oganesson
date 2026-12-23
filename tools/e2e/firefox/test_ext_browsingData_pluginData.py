"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_browsingData_pluginData.html.

The add-on's code is Firefox's, as it is. As in Firefox, there are no plugins
and so no data to clear: the test is that the calls don't reject."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''async function background() {
    const REFERENCE_DATE = Date.now();
    const TEST_CASES = [
      // Clear plugin data with no since value.
      {},
      // Clear pluginData with recent since value.
      { since: REFERENCE_DATE - 20000 },
      // Clear pluginData with old since value.
      { since: REFERENCE_DATE - 1000000 },
      // Clear pluginData for specific hosts.
      { hostnames: ["bar.com", "baz.com"] },
      // Clear pluginData for no hosts.
      { hostnames: [] },
    ];

    for (let method of ["removePluginData", "remove"]) {
      for (let options of TEST_CASES) {
        browser.test.log(`Testing ${method} with ${JSON.stringify(options)}`);
        if (method == "removePluginData") {
          await browser.browsingData.removePluginData(options);
        } else {
          await browser.browsingData.remove(options, { pluginData: true });
        }
      }
    }

    browser.test.sendMessage("done");
  }''')


class BrowsingDataPluginDataTest(FirefoxTest):

    def test_01_plugin_data(self):
        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'permissions': ['tabs', 'browsingData'],
            })

        extension.startup()
        extension.await_message('done')
        extension.unload()
