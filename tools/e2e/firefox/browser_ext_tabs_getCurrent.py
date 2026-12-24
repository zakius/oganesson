"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_getCurrent.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_browserAction, head_pageAction


class TabsGetCurrentTest(FirefoxTest):

    def test_01_getCurrent(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
                'browser_action': {'default_popup': 'popup.html'},
            },
            files={
                'tab.js': JS('''function () {
        let url = document.location.href;

        browser.tabs.getCurrent(currentTab => {
          browser.test.assertEq(
            currentTab.url,
            url,
            "getCurrent in non-active background tab"
          );

          // Activate the tab.
          browser.tabs.onActivated.addListener(function listener({ tabId }) {
            if (tabId == currentTab.id) {
              browser.tabs.onActivated.removeListener(listener);

              browser.tabs.getCurrent(currentTab => {
                browser.test.assertEq(
                  currentTab.id,
                  tabId,
                  "in active background tab"
                );
                browser.test.assertEq(
                  currentTab.url,
                  url,
                  "getCurrent in non-active background tab"
                );

                browser.test.sendMessage("tab-finished");
              });
            }
          });
          browser.tabs.update(currentTab.id, { active: true });
        });
      }'''),
                'popup.js': JS('''function () {
        browser.tabs.getCurrent(tab => {
          browser.test.assertEq(tab, undefined, "getCurrent in popup script");
          browser.test.sendMessage("popup-finished");
        });
      }'''),
                'tab.html': '<head><meta charset="utf-8"><script src="tab.js"></script></head>',
                'popup.html': '<head><meta charset="utf-8"><script src="popup.js"></script></head>',
            },
            background=JS('''function () {
      browser.tabs.getCurrent(tab => {
        browser.test.assertEq(
          tab,
          undefined,
          "getCurrent in background script"
        );
        browser.test.sendMessage("background-finished");
      });

      browser.tabs.create({ url: "tab.html", active: false });
    }'''))

        extension.startup()

        extension.await_message('background-finished')
        extension.await_message('tab-finished')

        self.browser.click_view(self.browser.toolbar_button(extension.id))
        head_pageAction.wait_popup_shown(self)
        extension.await_message('popup-finished')
        head_browserAction.close_browser_action(self, extension)

        # The extension tab is automatically closed when the extension unloads.
        extension.unload()
