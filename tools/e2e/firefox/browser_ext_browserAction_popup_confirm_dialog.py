"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_browserAction_popup_confirm_dialog.js.

The add-on's code is Firefox's, as it is. clickBrowserAction() is a real
click on the add-on's toolbar button. Firefox shows confirm() as a dialog over
the popup's own page, and checks that this layer has the popup's size and its
buttons are inside the popup, where they could be cut off. This browser's
dialog is a window of its own (Chromium's MessageBoxView), so the port checks
that the dialog's text and its two buttons show, clicks OK as
PromptTestUtils.handlePrompt() does, and leaves out the sizes.
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head_browserAction


class BrowserActionPopupConfirmDialogTest(FirefoxTest):

    # Regression test for bug 2070028: window.confirm() called from a
    # browser_action popup panel should show the dialog on top of the
    # browser_action popup panel browser.
    def test_01_browserAction_popup_confirm_dialog_is_visible(self):
        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_popup': 'popup.html',
                    'browser_style': False,
                },
            },
            files={
                'popup.html': '''<!DOCTYPE html><html>
        <head>
          <style>
            body {
              width: 250px;
              height: 200px;
            }
          </style>
        </head>
        <body>
          popup
          <script src="popup.js"></script>
        </body>
      </html>''',
                'popup.js': JS('''function () {
        browser.test.onMessage.addListener(msg => {
          if (msg !== "call-confirm") {
            browser.test.fail(`Got unexpected test message ${msg}`);
            return;
          }
          confirm("WebExtension popup panel confirm call");
          browser.test.sendMessage("call-confirm:done");
        });
        browser.test.sendMessage("popup-ready");
      }'''),
            })

        extension.startup()

        popup = head_browserAction.open_browser_action_panel(self, extension, pinned=True)
        extension.await_message('popup-ready')

        # extension.send_message() would wait for the listener, which waits
        # for the user's answer.
        popup.eval('void setTimeout(() => __fxtestDeliver(["call-confirm"]))', gesture=False)

        # Wait for prompt to be shown
        self.browser.wait_view('MessageBoxView')
        self.browser.wait_view('MdTextButton', Text='Cancel')

        # Handle the confirm prompt: the dialog can ignore a click in its
        # first moments.
        def answered():
            for button in self.browser.views('MdTextButton', Text='OK'):
                if button.visible:
                    self.browser.click_view(button)
            return any(message[0] == 'call-confirm:done' for message in extension.messages)
        self.wait_reports(answered, "the confirm dialog's answer")

        # Wait for the popup panel to have got confirm model result
        extension.await_message('call-confirm:done')

        head_browserAction.close_browser_action(self, extension)
        extension.unload()
