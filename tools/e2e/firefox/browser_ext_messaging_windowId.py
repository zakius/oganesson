"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_messaging_windowId.js.

The add-on's code is Firefox's, as it is. The sidebar opens with the add-on, so
its checks come first, where Firefox's test shows the sidebar last; it is one
of each window, and the moved tab's window has none."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_browserAction

HTML = '<!DOCTYPE html><meta charset="utf-8"><script src="{}"></script>'

BACKGROUND = JS(r'''async function () {
      let newWindowId;
      browser.runtime.onMessage.addListener((message, sender) => {
        if (message.source === "from-content-moved") {
          browser.test.assertEq(
            sender.tab.windowId,
            newWindowId,
            "Content script sender.tab.windowId should match the new window id"
          );
          browser.test.assertEq(
            sender.windowId,
            newWindowId,
            "Content script sender.windowId should match the new window id"
          );
          browser.windows.remove(newWindowId).then(() => {
            browser.test.sendMessage("content-moved-tested");
          });
        } else if (message.source === "from-content") {
          browser.test.assertEq(
            sender.tab.windowId,
            sender.windowId,
            "Content script sender.windowId should match sender.tab.windowId"
          );
          browser.test.sendMessage("content-tested");

          browser.windows.create({ tabId: sender.tab.id }).then(newWindow => {
            newWindowId = newWindow.id;
            browser.tabs.sendMessage(newWindow.tabs[0].id, {
              command: "check-moved",
            });
          });
        } else if (message.source === "from-popup") {
          browser.test.assertEq(
            message.currentWindowId,
            sender.windowId,
            "Popup sender.windowId should strictly match browser.windows.getCurrent()"
          );
          browser.test.sendMessage("popup-tested");
        } else if (message.source === "from-sidebar") {
          browser.test.assertEq(
            message.currentWindowId,
            sender.windowId,
            "Sidebar sender.windowId should strictly match browser.windows.getCurrent()"
          );

          // Broadcast to the sidebar to test the background script's sender object
          browser.runtime.sendMessage({ source: "from-background" });
        }
      });

      browser.test.sendMessage("background-ready");
    }''')

POPUP = JS(r'''async function () {
        browser.windows.getCurrent().then(currentWindow => {
          browser.runtime.sendMessage({
            source: "from-popup",
            currentWindowId: currentWindow.id,
          });
        });
      }''')

SIDEBAR = JS(r'''async function () {
        browser.runtime.onMessage.addListener((message, sender) => {
          if (message.source === "from-background") {
            browser.test.assertEq(
              undefined,
              sender.windowId,
              "Background script sender should not have a windowId"
            );
            browser.test.sendMessage("sidebar-and-background-tested");
          }
        });

        browser.windows.getCurrent().then(currentWindow => {
          browser.runtime.sendMessage({
            source: "from-sidebar",
            currentWindowId: currentWindow.id,
          });
        });
      }''')

CONTENT = JS(r'''async function () {
        browser.runtime.onMessage.addListener(message => {
          if (message.command === "check-moved") {
            browser.runtime.sendMessage({ source: "from-content-moved" });
          }
        });

        browser.runtime.sendMessage({ source: "from-content" });
      }''')


class MessagingWindowIdTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>example</title>')}

    def test_01_sender_windowId(self):
        extension = self.load_extension(
            use_addon_manager='temporary',
            manifest={
                'manifest_version': 3,
                'action': {
                    'default_popup': 'popup.html',
                    'default_area': 'navbar',
                },
                'sidebar_action': {
                    'default_panel': 'sidebar.html',
                },
                'content_scripts': [
                    {
                        'matches': ['*://example.com/*'],
                        'js': ['content.js'],
                    },
                ],
            },
            background=BACKGROUND,
            files={
                'popup.html': HTML.format('popup.js'),
                'popup.js': POPUP,
                'sidebar.html': HTML.format('sidebar.js'),
                'sidebar.js': SIDEBAR,
                'content.js': CONTENT,
            })

        extension.startup()
        extension.await_message('background-ready')

        # Testing sidebar and background messaging
        extension.await_message('sidebar-and-background-tested')

        # Testing content script messaging. The tab closes with its new window.
        self.browser.new_tab('http://example.com/').close()
        extension.await_message('content-tested')
        extension.await_message('content-moved-tested')

        # Testing popup messaging
        button = self.browser.toolbar_button(extension.id)
        self.browser.click_view(button)
        extension.await_message('popup-tested')
        head_browserAction.close_browser_action(self, extension)

        extension.unload()
