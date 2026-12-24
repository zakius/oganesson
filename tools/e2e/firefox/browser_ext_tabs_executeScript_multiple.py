"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_executeScript_multiple.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_tab_pages
from firefox.head import BASE


class TabsExecuteScriptMultipleTest(FirefoxTest):
    hosts = head_tab_pages.HOSTS
    routes = head_tab_pages.ROUTES

    def test_01_testExecuteScript(self):
        tab = self.open_tab(f'{BASE}file_dummy.html')

        extension = self.load_extension(
            manifest={
                'permissions': ['http://mochi.test/'],
            },
            background=JS('''async function background() {
    try {
      await browser.tabs.executeScript({ code: "this.foo = 'bar'" });
      await browser.tabs.executeScript({ file: "script.js" });

      let [result1] = await browser.tabs.executeScript({
        code: "[this.foo, this.bar]",
      });
      let [result2] = await browser.tabs.executeScript({ file: "script2.js" });

      browser.test.assertEq(
        "bar,baz",
        String(result1),
        "executeScript({code}) result"
      );
      browser.test.assertEq(
        "bar,baz",
        String(result2),
        "executeScript({file}) result"
      );

      browser.test.notifyPass("executeScript-multiple");
    } catch (e) {
      browser.test.fail(`Error: ${e} :: ${e.stack}`);
      browser.test.notifyFail("executeScript-multiple");
    }
  }'''),
            files={
                'script.js': JS('''function () {
        this.bar = "baz";
      }'''),
                'script2.js': '[this.foo, this.bar]',
            })

        extension.startup()

        extension.await_finish('executeScript-multiple')

        extension.unload()
        self.browser.close_target(tab)
