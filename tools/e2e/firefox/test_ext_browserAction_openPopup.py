"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_browserAction_openPopup.html.

The add-ons' code is Firefox's, as it is. https://www.example.com is a local
HTTPS server here. closeBrowserAction() closes the popup's page
(head_browserAction.close_browser_action()). Firefox's pref
extensions.openPopupWithoutUserGesture.enabled is on by default and has no
equal here: openPopup() needs no user gesture.

A difference kept on purpose: in Firefox, openPopup() while the add-on handles
user input also gives it activeTab. Here only the user's own click on the
add-on's button, shortcut or menu item does, as in Chromium: user input on a web
page reaches an add-on through its content script, and must not hand it the tab.
So the first test expects no tab URL either.
"""

from extension_test_utils import JS
from firefox import head, head_browserAction

MANIFEST = {
    'browser_specific_settings': {
        'gecko': {
            'id': 'open-popup@tests.mozilla.org',
        },
    },
    'browser_action': {
        'default_popup': 'popup.html',
    },
    'permissions': ['activeTab'],
}


class BrowserActionOpenPopupTest(head.HttpsTest):
    https_host = 'www.example.com'

    def active_tab_permissions(self, with_handling_user_input):
        extension = self.load_extension(
            manifest=MANIFEST,
            background=JS('''async function(withHandlingUserInput) {
    let tabPromise;
    let tabLoadedPromise = new Promise(resolve => {
      // Wait for the tab to actually finish loading (bug 1589734)
      browser.tabs.onUpdated.addListener(async (id, { status }) => {
        if (id === (await tabPromise).id && status === "complete") {
          resolve();
        }
      });
    });
    tabPromise = browser.tabs.create({ url: "https://www.example.com" });
    tabLoadedPromise.then(() => {
      // Once the popup opens, check if we have activeTab permission
      browser.runtime.onMessage.addListener(async msg => {
        if (msg === "popup-open") {
          let tabs = await browser.tabs.query({});

          browser.test.assertEq(
            0,
            tabs.filter((t) => typeof t.url !== "undefined").length,
            "active tab permission not granted by openPopup()"
          );

          await browser.tabs.remove((await tabPromise).id);
          browser.test.sendMessage("activeTabsChecked");
        }
      });

      if (withHandlingUserInput) {
        browser.test.withHandlingUserInput(() => {
          browser.browserAction.openPopup();
        });
      } else {
        browser.browserAction.openPopup();
      }
    })
  }''', 'true' if with_handling_user_input else 'false'),
            files={
                'popup.html': '<!DOCTYPE html><meta charset="utf-8">'
                              '<script src="popup.js"></script>',
                'popup.js': JS('''async function() {
        browser.runtime.sendMessage("popup-open");
      }'''),
            })

        extension.startup()
        extension.await_message('activeTabsChecked')
        head_browserAction.close_browser_action(self, extension)
        extension.unload()

    def test_01_browserAction_openPopup_activeTab(self):
        self.active_tab_permissions(True)

    def test_02_browserAction_openPopup_non_activeTab(self):
        self.active_tab_permissions(False)

    def test_03_browserAction_openPopup_invalid_states(self):
        extension = self.load_extension(
            manifest=MANIFEST,
            background=JS('''async function() {
      await browser.browserAction.setPopup({ popup: "" })
      await browser.test.assertRejects(
        browser.browserAction.openPopup(),
        "No popup URL is set",
        "Should throw when no URL is set"
      );

      await browser.browserAction.disable()
      await browser.test.assertRejects(
        browser.browserAction.openPopup(),
        "Popup is disabled",
        "Should throw when disabled"
      );

      browser.test.notifyPass("invalidStates");
    }'''))

        extension.startup()
        extension.await_finish('invalidStates')
        extension.unload()

    def test_04_browserAction_openPopup_no_click_event(self):
        extension = self.load_extension(
            manifest=MANIFEST,
            background=JS('''async function() {
      let clicks = 0;

      browser.browserAction.onClicked.addListener(() => {
        clicks++;
      });

      // Test with popup set
      await browser.browserAction.openPopup();
      browser.test.sendMessage("close-popup");

      browser.test.onMessage.addListener(async (msg) => {
        if (msg === "popup-closed") {
          // Test without popup
          await browser.browserAction.setPopup({ popup: "" });

          await browser.test.assertRejects(
            browser.browserAction.openPopup(),
            "No popup URL is set",
            "Should throw when no URL is set"
          );

          // We expect the last call to be a no-op, so there isn't really anything
          // to wait on. Instead, check that no clicks are registered after waiting
          // for a sufficient amount of time.
          // eslint-disable-next-line mozilla/no-arbitrary-setTimeout
          setTimeout(() => {
            browser.test.assertEq(0, clicks, "onClicked should not be called");
            browser.test.notifyPass("noClick");
          }, 1000);
        }
      });
    }'''))

        def close_popup():
            head_browserAction.close_browser_action(self, extension)
            extension.send_message('popup-closed')
        extension.on_message('close-popup', close_popup)

        extension.startup()
        extension.await_finish('noClick')
        extension.unload()
