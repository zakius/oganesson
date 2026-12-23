"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_browsingData.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''async function background() {
    const UNSUPPORTED_DATA_TYPES = ["appcache", "fileSystems", "webSQL"];

    await browser.test.assertRejects(
      browser.browsingData.remove(
        { originTypes: { protectedWeb: true } },
        { cookies: true }
      ),
      "Firefox does not support protectedWeb or extension as originTypes.",
      "Expected error received when using protectedWeb originType."
    );

    await browser.test.assertRejects(
      browser.browsingData.removeCookies({ originTypes: { extension: true } }),
      "Firefox does not support protectedWeb or extension as originTypes.",
      "Expected error received when using extension originType."
    );

    for (let dataType of UNSUPPORTED_DATA_TYPES) {
      let dataTypes = {};
      dataTypes[dataType] = true;
      browser.test.assertThrows(
        () => browser.browsingData.remove({}, dataTypes),
        /Type error for parameter dataToRemove/,
        `Expected error received when using ${dataType} dataType.`
      );
    }

    browser.test.notifyPass("invalidArguments");
  }''')


class BrowsingDataTest(FirefoxTest):

    def test_01_invalid_arguments(self):
        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'permissions': ['browsingData'],
            })

        extension.startup()
        extension.await_finish('invalidArguments')
        extension.unload()
