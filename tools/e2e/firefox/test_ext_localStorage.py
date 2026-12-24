"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_localStorage.js.

The add-on's code is Firefox's, as it is. Firefox's test loads the add-on
again after each step; here the user turns it off and on, since removing an
add-on deletes its data."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND_SCRIPT = JS(r'''function backgroundScript() {
  let hasRun = localStorage.getItem("has-run");
  let result;
  if (!hasRun) {
    localStorage.setItem("has-run", "yup");
    localStorage.setItem("test-item", "item1");
    result = "item1";
  } else {
    let data = localStorage.getItem("test-item");
    if (data == "item1") {
      localStorage.setItem("test-item", "item2");
      result = "item2";
    } else if (data == "item2") {
      localStorage.removeItem("test-item");
      result = "deleted";
    } else if (!data) {
      localStorage.clear();
      result = "cleared";
    }
  }
  browser.test.sendMessage("result", result);
  browser.test.notifyPass("localStorage");
}''')

ID = 'test-webextension@mozilla.com'


class LocalStorageTest(FirefoxTest):
    def test_01_localStorage(self):
        extension = self.load_extension(
            manifest={'browser_specific_settings': {'gecko': {'id': ID}}},
            background=BACKGROUND_SCRIPT)
        extension.startup()

        results = ['item1', 'item2', 'deleted', 'cleared', 'item1']
        for number, expected in enumerate(results):
            if number:
                extension.set_enabled(False)
                extension.set_enabled(True)
            actual = extension.await_message('result')
            extension.await_finish('localStorage')
            self.assertEqual(actual, expected, 'got expected localStorage data')

        extension.unload()
