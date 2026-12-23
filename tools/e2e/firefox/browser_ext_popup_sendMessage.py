"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_popup_sendMessage.js.

The add-ons' code is Firefox's, as it is. clickBrowserAction() and
clickPageAction() are real clicks on the add-on's buttons in the toolbar and
the location bar, and the popups close by their pages
(head_browserAction.close_browser_action()).
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_browserAction


def script_page(url):
    return (f'<html><head><meta charset="utf-8"><script src="{url}"></script></head>'
            f'<body>{url}</body></html>')


class PopupSendMessageTest(FirefoxTest):

    def test_01_popup_sendMessage_reply(self):
        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_popup': 'popup.html',
                    'browser_style': True,
                },

                'page_action': {
                    'default_popup': 'popup.html',
                    'browser_style': True,
                },
            },

            files={
                'popup.html': script_page('popup.js'),
                'popup.js': JS('''async function () {
        browser.runtime.onMessage.addListener(async msg => {
          if (msg == "popup-ping") {
            return "popup-pong";
          }
        });

        let response = await browser.runtime.sendMessage("background-ping");
        browser.test.sendMessage("background-ping-response", response);
      }'''),
            },

            background=JS('''async function background() {
      browser.runtime.onMessage.addListener(async msg => {
        if (msg == "background-ping") {
          let response = await browser.runtime.sendMessage("popup-ping");

          browser.test.sendMessage("popup-ping-response", response);

          await new Promise(resolve => {
            // Wait long enough that we're relatively sure the docShells have
            // been swapped. Note that this value is fairly arbitrary. The load
            // event that triggers the swap should happen almost immediately
            // after the message is sent. The extra quarter of a second gives us
            // enough leeway that we can expect to respond after the swap in the
            // vast majority of cases.
            setTimeout(resolve, 250);
          });

          return "background-pong";
        }
      });

      let [tab] = await browser.tabs.query({
        active: true,
        currentWindow: true,
      });

      await browser.pageAction.show(tab.id);

      browser.test.sendMessage("page-action-ready");
    }'''))

        extension.startup()

        self.browser.click_view(head.action_button(self))

        pong = extension.await_message('background-ping-response')
        self.is_(pong, 'background-pong', 'Got pong')

        pong = extension.await_message('popup-ping-response')
        self.is_(pong, 'popup-pong', 'Got pong')

        head_browserAction.close_browser_action(self, extension)

        extension.await_message('page-action-ready')

        head.click_page_action(self, extension)

        pong = extension.await_message('background-ping-response')
        self.is_(pong, 'background-pong', 'Got pong')

        pong = extension.await_message('popup-ping-response')
        self.is_(pong, 'popup-pong', 'Got pong')

        head_browserAction.close_browser_action(self, extension)

        extension.unload()

    def test_02_popup_close_then_sendMessage(self):
        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_popup': 'popup.html',
                },
            },

            files={
                'popup.html': '<meta charset="utf-8"><script src="popup.js" defer></script>ghost',
                'popup.js': JS('''function () {
        browser.tabs.query({ active: true }).then(() => {
          // NOTE: the message will be sent _after_ the popup is closed below.
          browser.runtime.sendMessage("sent-after-closed");
        });
        window.close();
      }'''),
            },

            background=JS('''async function background() {
      browser.runtime.onMessage.addListener(msg => {
        browser.test.assertEq(msg, "sent-after-closed", "Message from popup.");
        browser.test.sendMessage("done");
      });
      browser.test.sendMessage("ready");
    }'''))

        extension.startup()
        extension.await_message('ready')

        self.browser.click_view(head.action_button(self))
        extension.await_message('done')

        extension.unload()
