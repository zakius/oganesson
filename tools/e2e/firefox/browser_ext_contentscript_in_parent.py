"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_contentscript_in_parent.js.

The add-on's code is Firefox's, as it is. The browser's own page is
chrome://settings/ in place of about:preferences. Left out: Firefox's count of
scripts that its parent process loads (Glean)."""

from extension_test_utils import JS, FirefoxTest


class ContentScriptInParentTest(FirefoxTest):

    def test_no_script_in_browser_page(self):
        fail = 'browser.test.fail("content-script-run");'
        tab = self.open_tab('chrome://settings/')
        extension = self.load_extension(
            manifest={'permissions': ['tabs', '<all_urls>'], 'user_scripts': {}},
            background=JS('''function background() {
    browser.test.onMessage.addListener(async msg => {
      if (msg !== "execute") {
        return;
      }
      browser.tabs.executeScript({
        file: "execute_script.js",
        allFrames: true,
        matchAboutBlank: true,
        runAt: "document_start",
      });

      await browser.userScripts.register({
        js: [{ file: "user_script.js" }],
        matches: ["<all_urls>"],
        matchAboutBlank: true,
        allFrames: true,
        runAt: "document_start",
      });

      await browser.contentScripts.register({
        js: [{ file: "content_script.js" }],
        matches: ["<all_urls>"],
        matchAboutBlank: true,
        allFrames: true,
        runAt: "document_start",
      });

      browser.test.sendMessage("executed");
    });
  }'''),
            files={
                # Fail if this ever executes.
                'execute_script.js': fail,
                'user_script.js': fail,
                'content_script.js': fail,
            })
        extension.startup()
        extension.send_message('execute')
        extension.await_message('executed')

        # Do another load.
        self.browser.close_target(tab)
        self.browser.close_target(self.open_tab('chrome://settings/'))
        extension.unload()
