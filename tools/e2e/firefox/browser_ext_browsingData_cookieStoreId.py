"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_browsingData_cookieStoreId.js.

The add-ons' code is Firefox's, but for the container: Firefox's container 1
is Personal, as this browser's first, whose cookieStoreId is
firefox-container-personal. firefox-container-100000 is a container that
doesn't exist here either.

Each task turns on Firefox's pref privacy.userContext.enabled, and turns it
off again at its end; this browser's containers are always on, so the port
has no such steps."""

from extension_test_utils import JS, FirefoxTest

REMOVE_UNSUPPORTED = JS(r'''async function background() {
      for (let dataType of [
        "cache",
        "downloads",
        "formData",
        "history",
        "passwords",
        "pluginData",
        "serviceWorkers",
      ]) {
        await browser.test.assertRejects(
          browser.browsingData.remove(
            { cookieStoreId: "firefox-default" },
            {
              [dataType]: true,
            }
          ),
          `Firefox does not support clearing ${dataType} with 'cookieStoreId'.`,
          `Should reject for unsupported dataType: ${dataType}`
        );
      }

      // Smoke test that doesn't delete anything.
      await browser.browsingData.remove(
        { cookieStoreId: "firefox-container-personal" },
        {}
      );

      browser.test.sendMessage("done");
    }''')

INVALID_ID = JS(r'''async function background() {
      for (let cookieStoreId of [
        "firefox-DEFAULT", // should be "firefox-default"
        "firefox-private222",
        "firefox",
        "firefox-container-",
        "firefox-container-100000",
      ]) {
        await browser.test.assertRejects(
          browser.browsingData.remove({ cookieStoreId }, { cookies: true }),
          `Invalid cookieStoreId: ${cookieStoreId}`,
          `Should reject invalid cookieStoreId: ${cookieStoreId}`
        );
      }

      browser.test.sendMessage("done");
    }''')


class BrowsingDataCookieStoreIdTest(FirefoxTest):

    def test_01_remove_unsupported(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['browsingData'],
            },
            background=REMOVE_UNSUPPORTED)

        extension.startup()
        extension.await_message('done')
        extension.unload()

    def test_02_invalid_id(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['browsingData'],
            },
            background=INVALID_ID)

        extension.startup()
        extension.await_message('done')
        extension.unload()
