"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_incognito_popup.js.

The add-ons' code is Firefox's, as it is. The buttons of all windows are
counted together, since a view doesn't say whose window it is in."""

import time

from extension_test_utils import JS
from firefox import head
from firefox.head_tabs import HTML, ROUTES, TabsTest
from harness import Page


class IncognitoPopupTest(TabsTest):
    routes = {**ROUTES, '/incognito': (200, HTML, b'<!DOCTYPE html><title>incognito</title>')}

    def test_01_incognito_popup(self):
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={
                'permissions': ['tabs'],
                'browser_action': {
                    'default_popup': 'popup.html',
                    'default_area': 'navbar',
                },
                'page_action': {
                    'default_popup': 'popup.html',
                },
            },
            background=JS('''async function () {
      let resolveMessage;
      browser.runtime.onMessage.addListener(msg => {
        if (resolveMessage && msg.message == "popup-details") {
          resolveMessage(msg);
        }
      });

      const awaitPopup = windowId => {
        return new Promise(resolve => {
          resolveMessage = resolve;
        }).then(msg => {
          browser.test.assertEq(
            windowId,
            msg.windowId,
            "Got popup message from correct window"
          );
          return msg;
        });
      };

      const testWindow = async window => {
        const [tab] = await browser.tabs.query({
          active: true,
          windowId: window.id,
        });

        await browser.pageAction.show(tab.id);
        browser.test.sendMessage("click-pageAction");

        let msg = await awaitPopup(window.id);
        browser.test.assertEq(
          window.incognito,
          msg.incognito,
          "Correct incognito status in pageAction popup"
        );

        browser.test.sendMessage("click-browserAction");

        msg = await awaitPopup(window.id);
        browser.test.assertEq(
          window.incognito,
          msg.incognito,
          "Correct incognito status in browserAction popup"
        );
      };

      const testNonPrivateWindow = async () => {
        const window = await browser.windows.getCurrent();
        await testWindow(window);
      };

      const testPrivateWindow = async () => {
        const URL = "https://example.com/incognito";
        const windowReady = new Promise(resolve => {
          browser.tabs.onUpdated.addListener(
            function listener(tabId, changed, tab) {
              if (changed.status == "complete" && tab.url == URL) {
                browser.tabs.onUpdated.removeListener(listener);
                resolve();
              }
            }
          );
        });

        const window = await browser.windows.create({
          incognito: true,
          url: URL,
        });
        await windowReady;

        await testWindow(window);
      };

      browser.test.onMessage.addListener(async msg => {
        switch (msg) {
          case "test-nonprivate-window":
            await testNonPrivateWindow();
            break;
          case "test-private-window":
            await testPrivateWindow();
            break;
          default:
            browser.test.fail(
              `Unexpected test message: ${JSON.stringify(msg)}`
            );
        }

        browser.test.sendMessage(`${msg}:done`);
      });

      browser.test.sendMessage("bgscript:ready");
    }'''),
            files={
                'popup.html': '<html><head><meta charset="utf-8">'
                              '<script src="popup.js"></script></head></html>',
                'popup.js': JS('''async function () {
        let win = await browser.windows.getCurrent();
        browser.runtime.sendMessage({
          message: "popup-details",
          windowId: win.id,
          incognito: browser.extension.inIncognitoContext,
        });
        window.close();
      }'''),
            })

        extension.startup()
        extension.await_message('bgscript:ready')

        # The popups close themselves.
        for message in 'test-nonprivate-window', 'test-private-window':
            extension.send_message(message)
            extension.await_message('click-pageAction')
            head.click_page_action(self, extension)

            extension.await_message('click-browserAction')
            self.browser.click_view(head.action_button(self))

            extension.await_message(f'{message}:done')

        private = next(target for target in self.browser.targets()
                       if target['url'] == 'https://example.com/incognito')
        head.close_window(self, head.window_of(self, Page(private)))

        extension.unload()

    def shown_page_actions(self, extension):
        """How many windows show the add-on's page action button. A window's
        node id counts for one Browser.views() only."""
        return sum(view.visible for view in self.browser.views('FirefoxPageActionView',
                                                               ExtensionId=extension.id))

    def test_02_pageAction_incognito_not_allowed(self):
        url = 'https://example.com/'
        extension = self.load_extension(
            manifest={
                'permissions': ['*://example.com/*'],
                'page_action': {
                    'show_matches': ['<all_urls>'],
                    'pinned': True,
                },
            })

        extension.startup()
        self.open_foreground_tab(url)
        # pageAction button state correct in non-PB
        head.wait_page_action_button(self, extension)
        self.assertEqual(self.shown_page_actions(extension), 1, 'the button is in the normal window')

        private_tab = head.open_private_window(self)
        self.load_url(private_tab, url)
        # Time for a wrong button to show up.
        time.sleep(1)
        self.assertEqual(self.shown_page_actions(extension), 1,
                         'pageAction button shows in one window alone')

        # The last button is the normal window's.
        head.close_window(self, head.window_of(self, private_tab))
        self.assertEqual(self.shown_page_actions(extension), 1,
                         'pageAction button still shows in the normal window')
        extension.unload()
