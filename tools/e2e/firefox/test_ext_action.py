"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_action.html.

The add-ons' code is Firefox's, as it is. AppTestDelegate.clickBrowserAction()
is a real click on the add-on's toolbar button. closeBrowserAction() closes
the action's popup, and this add-on has none: it does nothing.

One text differs: where a parameter takes one of several types, Firefox's error
says what the value misses for each of them ("must either: be an object value,
or be at least 0"), and this browser's only that it fits none. The port checks
that isEnabled(-1) throws an error that names the method.
"""

from extension_test_utils import JS, FirefoxTest


class ActionTest(FirefoxTest):

    def test_01_action_onClicked(self):
        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
                'action': {},
            },
            background=JS('''function background() {
      browser.action.onClicked.addListener(async () => {
        browser.test.notifyPass("action-clicked");
      });

      browser.test.sendMessage("background-ready");
    }'''))

        extension.startup()
        extension.await_message('background-ready')

        self.browser.click_view(self.browser.toolbar_button(extension.id))
        extension.await_finish('action-clicked')

        extension.unload()

    def test_02_action_isEnabled(self):
        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
                'action': {},
            },
            background=JS('''async function background() {
      browser.test.assertTrue(
        await browser.action.isEnabled(),
        "action.isEnabled() true by default"
      );

      const [tab] = await browser.tabs.query({
        active: true,
        currentWindow: true,
      });
      browser.test.assertTrue(
        await browser.action.isEnabled(tab.id),
        "action.isEnabled(tabId) returns true by default"
      );
      await browser.action.disable(tab.id);

      browser.test.assertTrue(
        await browser.action.isEnabled(),
        "action.isEnabled() still true despite disable() for tab"
      );

      // isEnabled with integer tabId signature:
      browser.test.assertFalse(
        await browser.action.isEnabled(tab.id),
        "action.isEnabled(tabId) matches disable(tabId) call"
      );
      browser.test.assertThrows(
        () => browser.action.isEnabled(-1),
        /action.isEnabled/,
        "action.isEnabled(tabId) requires a valid tabId"
      );

      // isEnabled with object details signature:
      browser.test.assertFalse(
        await browser.action.isEnabled({ tabId: tab.id }),
        "action.isEnabled({ tabId }) matches disable(tabId) call"
      );

      await browser.action.disable();
      browser.test.assertFalse(
        await browser.action.isEnabled(),
        "action.isEnabled() returns false after disabling globally"
      );

      browser.test.sendMessage("done");
    }'''))

        extension.startup()
        extension.await_message('done')
        extension.unload()
