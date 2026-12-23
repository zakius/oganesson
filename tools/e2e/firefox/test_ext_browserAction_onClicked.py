"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_browserAction_onClicked.html.

The add-on's code is Firefox's, as it is. AppTestDelegate.clickBrowserAction()
is a real click on the add-on's toolbar button. closeBrowserAction() closes
the action's popup, and this add-on has none: it does nothing. Left out of
test_02_browserAction_onClicked_persistent_event: assertPersistentListeners(),
which reads Gecko's primed listeners. `terminateBackground()` is quick with
EVENT_PAGE_ARGS.
"""

from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest


class BrowserActionOnClickedTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)

    def create_extension(self, background=None):
        return self.load_extension(
            manifest={
                'browser_action': {},
                'background': background or {},
            },
            background=JS('''async function background() {
      async function checkIsHandlingUserInput() {
        try {
          // permissions.request is declared with requireUserInput,
          // so it would reject if inputHandling is false.
          let granted = await browser.permissions.request({});
          // We haven't requested any permissions, so the API call grants the
          // requested permissions without actually prompting the user.
          browser.test.assertTrue(granted, "empty permissions granted");
          return true;
        } catch (e) {
          browser.test.assertEq(
            e?.message,
            "permissions.request may only be called from a user input handler",
            "Expected error when permissions.request rejects"
          );
          return false;
        }
      }
      browser.browserAction.onClicked.addListener(async () => {
        browser.test.assertTrue(
          await checkIsHandlingUserInput(),
          "browserAction.onClicked is handling user input"
        );
        browser.test.notifyPass("action-clicked");
      });

      browser.test.assertFalse(
        await checkIsHandlingUserInput(),
        "not handling user input by default"
      );
      browser.test.sendMessage("background-ready");
    }'''))

    def click_browser_action(self, extension):
        self.browser.click_view(self.browser.toolbar_button(extension.id))

    def test_01_browserAction_onClicked_and_inputHandling(self):
        extension = self.create_extension()

        extension.startup()
        extension.await_message('background-ready')

        self.click_browser_action(extension)
        extension.await_finish('action-clicked')

        extension.unload()

    def test_02_browserAction_onClicked_persistent_event(self):
        extension = self.create_extension({'persistent': False})

        extension.startup()
        extension.await_message('background-ready')

        extension.terminate_background()

        self.click_browser_action(extension)

        # Background script will run again.
        extension.await_message('background-ready')
        extension.await_finish('action-clicked')

        extension.unload()
