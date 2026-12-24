"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_executeScript_file.js.

The add-ons' code is Firefox's, as it is. Firefox turns its pref
extensions.webextensions.fileSchemeAccess.requireOptIn off, so that every
add-on may access file: URLs; an unpacked add-on, as the test's are, may too."""

import tempfile
from pathlib import Path

from extension_test_utils import JS, FirefoxTest
from firefox import head


class TabsExecuteScriptFileTest(FirefoxTest):

    def setUp(self):
        super().setUp()
        page = Path(tempfile.mkdtemp(prefix='oganesson-executescript-file-')) / 'file_dummy.html'
        page.write_bytes(head.FILE_DUMMY_HTML)
        self.file_url = page.as_uri()

    def test_01_testExecuteScript_at_file_url(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs', 'file:///*'],
            },
            background=JS('''function() {
      browser.test.onMessage.addListener(async () => {
        try {
          const [tab] = await browser.tabs.query({ url: "file://*/*/*dummy*" });
          const result = await browser.tabs.executeScript(tab.id, {
            code: "location.protocol",
          });
          browser.test.assertEq(
            "file:",
            result[0],
            "Script executed correctly in new tab"
          );
          browser.test.notifyPass("executeScript");
        } catch (e) {
          browser.test.fail(`Error: ${e} :: ${e.stack}`);
          browser.test.notifyFail("executeScript");
        }
      });
    }'''))
        extension.startup()

        tab = self.open_tab(self.file_url)

        extension.send_message()
        extension.await_finish('executeScript')

        self.browser.close_target(tab)

        extension.unload()

    def test_02_testExecuteScript_at_file_url_with_activeTab(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['activeTab'],
                'browser_action': {},
            },
            background=JS('''function() {
      browser.browserAction.onClicked.addListener(async tab => {
        try {
          const result = await browser.tabs.executeScript(tab.id, {
            code: "location.protocol",
          });
          browser.test.assertEq(
            "file:",
            result[0],
            "Script executed correctly in active tab"
          );
          browser.test.notifyPass("executeScript");
        } catch (e) {
          browser.test.fail(`Error: ${e} :: ${e.stack}`);
          browser.test.notifyFail("executeScript");
        }
      });

      browser.test.onMessage.addListener(async () => {
        await browser.test.assertRejects(
          browser.tabs.executeScript({ code: "location.protocol" }),
          /Missing host permission for the tab/,
          "activeTab not active yet, executeScript should be rejected"
        );
        browser.test.sendMessage("next-step");
      });
    }'''))
        extension.startup()

        # Before the tab opens, as it pins the button from a tab of its own.
        button = self.browser.toolbar_button(extension.id)
        tab = self.open_tab(self.file_url)

        extension.send_message()
        extension.await_message('next-step')

        self.browser.click_view(button)
        extension.await_finish('executeScript')

        self.browser.close_target(tab)

        extension.unload()
