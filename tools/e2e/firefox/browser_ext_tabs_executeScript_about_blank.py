"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_executeScript_about_blank.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest


class TabsExecuteScriptAboutBlankTest(FirefoxTest):

    def test_01_testExecuteScript_at_about_blank(self):
        extension = self.load_extension(
            manifest={
                'host_permissions': ['*://*/*'],  # allows script in top-level about:blank.
            },
            background=JS('''async function() {
      try {
        const tab = await browser.tabs.create({ url: "about:blank" });
        const result = await browser.tabs.executeScript(tab.id, {
          code: "location.href",
          matchAboutBlank: true,
        });
        browser.test.assertEq(
          "about:blank",
          result[0],
          "Script executed correctly in new tab"
        );
        await browser.tabs.remove(tab.id);
        browser.test.notifyPass("executeScript");
      } catch (e) {
        browser.test.fail(`Error: ${e} :: ${e.stack}`);
        browser.test.notifyFail("executeScript");
      }
    }'''))
        extension.startup()
        extension.await_finish('executeScript')
        extension.unload()
