"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_chrome_ext_downloads_open.html.

The add-ons' code is Firefox's, as it is. synthesizeKey() is a real key press
in the add-on's page, whose tab is active and has the keyboard focus.
"""

from extension_test_utils import JS, FirefoxTest
from harness import wait_for


class DownloadsOpenTest(FirefoxTest):

    def test_01_downloads_open_permission(self):
        extension = self.load_extension(
            background=JS('''function backgroundScript() {
    browser.test.assertEq(browser.downloads.open, undefined,
                          "`downloads.open` permission is required.");
    browser.test.notifyPass("downloads tests");
  }'''),
            manifest={
                'permissions': ['downloads'],
            })
        extension.startup()
        extension.await_finish('downloads tests')
        extension.unload()

    def test_02_downloads_open_requires_user_interaction(self):
        extension = self.load_extension(
            background=JS('''async function backgroundScript() {
    await browser.test.assertRejects(
      browser.downloads.open(10),
      "downloads.open may only be called from a user input handler",
      "The error is informative.");

    browser.test.notifyPass("downloads tests");
  }'''),
            manifest={
                'permissions': ['downloads', 'downloads.open'],
            })
        extension.startup()
        extension.await_finish('downloads tests')
        extension.unload()

    def test_03_downloads_open_invalid_id(self):
        extension = self.load_extension(
            background=JS('''function background() {
      browser.test.sendMessage("ready", browser.runtime.getURL("page.html"));
    }'''),
            files={
                'foo.txt': "It's the file called foo.txt.",
                'page.html': '''<html><head>
        <script src="page.js"></script>
      </head></html>''',
                'page.js': JS('''async function pageScript() {
    window.addEventListener("keypress", async function handler() {
      try {
        await browser.downloads.open(10);
        browser.test.sendMessage("download-open.result", {success: true});
      } catch (e) {
        browser.test.sendMessage("download-open.result", {
          success: false,
          error: e.message,
        });
      }
      window.removeEventListener("keypress", handler);
    });

    browser.test.sendMessage("page-ready");
  }'''),
            },
            manifest={
                'permissions': ['downloads', 'downloads.open'],
            })
        extension.startup()

        url = extension.await_message('ready')
        page = self.open_tab(url)
        extension.await_message('page-ready')

        if not page.eval('document.hasFocus()', gesture=False):
            self.browser.click_view(self.browser.wait_view('ContentsWebView'))
        wait_for(lambda: page.eval('document.hasFocus()', gesture=False),
                 what='the page to have the focus')
        self.browser.xdotool('key', 'a')
        result = extension.await_message('download-open.result')

        self.is_(result.get('success'), False, 'Opening download fails.')
        self.is_(result.get('error'), 'Invalid download id 10', 'The error is informative.')

        extension.unload()
