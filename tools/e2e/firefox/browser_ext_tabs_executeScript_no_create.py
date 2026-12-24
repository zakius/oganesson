"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_executeScript_no_create.js.

The add-on's code is Firefox's, as it is. The harness's own tab stands for
Firefox's openNewForegroundTab(): the add-on doesn't call tabs.create()."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_tab_pages
from firefox.head import BASE


class TabsExecuteScriptNoCreateTest(FirefoxTest):
    hosts = head_tab_pages.HOSTS
    routes = head_tab_pages.ROUTES

    def test_01_testExecuteScriptAtOnUpdated(self):
        url = f'{BASE}file_iframe_document.html'

        extension = self.load_extension(
            manifest={
                'permissions': ['http://mochi.test/', 'tabs'],
            },
            background=JS('''function background() {
    // Using variables to prevent listeners from running more than once, instead
    // of removing the listener. This is to minimize any IPC, since the bug that
    // is being tested is sensitive to timing.
    let ignore = false;
    let url;
    browser.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
      if (ignore) {
        return;
      }
      if (url && changeInfo.status === "loading" && tab.url === url) {
        ignore = true;
        browser.tabs
          .executeScript(tabId, {
            code: "document.URL",
          })
          .then(
            results => {
              browser.test.assertEq(
                url,
                results[0],
                "Content script should run"
              );
              browser.test.notifyPass("executeScript-at-onUpdated");
            },
            error => {
              browser.test.fail(`Unexpected error: ${error} :: ${error.stack}`);
              browser.test.notifyFail("executeScript-at-onUpdated");
            }
          );
        // (running this log call after executeScript to minimize IPC between
        //  onUpdated and executeScript.)
        browser.test.log(`Found expected navigation to ${url}`);
      } else {
        // The bug occurs when executeScript is called before a tab is
        // initialized.
        browser.tabs.executeScript(tabId, { code: "" });
      }
    });
    browser.test.onMessage.addListener(testUrl => {
      url = testUrl;
      browser.test.sendMessage("open-test-tab");
    });
  }'''))

        extension.startup()
        extension.send_message(url)
        extension.await_message('open-test-tab')
        tab = self.open_tab(url)

        extension.await_finish('executeScript-at-onUpdated')

        extension.unload()

        self.browser.close_target(tab)
