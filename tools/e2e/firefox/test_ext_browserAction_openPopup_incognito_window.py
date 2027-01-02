"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_browserAction_openPopup_incognito_window.html.

The add-ons' code is Firefox's, as it is. closeBrowserAction() closes the
popup's page (head_browserAction.close_browser_action()). Firefox's pref
extensions.openPopupWithoutUserGesture.enabled is on by default and has no
equal here: openPopup() needs no user gesture.
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head_browserAction


class BrowserActionOpenPopupIncognitoWindowTest(FirefoxTest):

    def get_incognito_window(self):
        """getIncognitoWindow(): the window's ID, and the add-on that closes it."""
        # Since events will be limited based on incognito, we need a
        # spanning extension to get the tab id so we can test access failure.
        window_watcher = self.load_extension(
            manifest={
                'permissions': ['tabs'],
            },
            background=JS('''function() {
      browser.windows.create({ incognito: true }).then(({ id: windowId }) => {
        browser.test.onMessage.addListener(async data => {
          if (data === "close") {
            await browser.windows.remove(windowId);
            browser.test.sendMessage("window-closed");
          }
        });

        browser.test.sendMessage("window-id", windowId);
      });
    }'''),
            incognito_override='spanning')

        window_watcher.startup()
        return window_watcher.await_message('window-id'), window_watcher

    def with_incognito_override(self, incognito_override):
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {
                    'gecko': {
                        'id': 'open-popup@tests.mozilla.org',
                    },
                },
                'browser_action': {
                    'default_popup': 'popup.html',
                },
                'permissions': ['activeTab'],
            },
            incognito_override=incognito_override,
            background=JS('''async function() {
      browser.test.onMessage.addListener(async ({ windowId, incognitoOverride }) => {
        const openPromise = browser.browserAction.openPopup({ windowId });

        if (incognitoOverride === "not_allowed") {
          await browser.test.assertRejects(
            openPromise,
            /Invalid window ID/,
            "Should prevent open popup call for incognito window"
          );
        } else {
          try {
            browser.test.assertEq(await openPromise, undefined, "openPopup resolved");
          } catch (e) {
            browser.test.fail(`Unexpected error: ${e}`);
          }
        }

        browser.test.sendMessage("incognitoWindow");
      });
    }'''),
            files={
                'popup.html': '<!DOCTYPE html><meta charset="utf-8">'
                              '<script src="popup.js"></script>',
                'popup.js': JS('''function() {
        browser.test.sendMessage("popup");
      }'''),
            })

        extension.startup()

        window_id, window_watcher = self.get_incognito_window()
        extension.send_message({'windowId': window_id, 'incognitoOverride': incognito_override})

        extension.await_message('incognitoWindow')

        # Wait for the popup to open - bug 1800100
        if incognito_override == 'spanning':
            self.watch_private_page(extension, 'popup.html')
            extension.await_message('popup')
            head_browserAction.close_browser_action(self, extension)

        extension.unload()

        window_watcher.send_message('close')
        window_watcher.await_message('window-closed')
        window_watcher.unload()

    def test_01_browserAction_openPopup_incognito_window_spanning(self):
        self.with_incognito_override('spanning')

    def test_02_browserAction_openPopup_incognito_window_not_allowed(self):
        self.with_incognito_override('not_allowed')
