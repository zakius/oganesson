"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_browserAction_openPopup_windowId.html.

The add-ons' code is Firefox's, as it is. AppTestDelegate.awaitExtensionPanel()
waits for the popup's page and its bubble, and closeBrowserAction() closes the
page (head_pageAction.await_extension_panel(),
head_browserAction.close_browser_action()). Firefox's pref
extensions.openPopupWithoutUserGesture.enabled is on by default and has no
equal here: openPopup() needs no user gesture. The minimized window's test runs
on Wayland (labwc): the harness's X11 display has no window manager, so no
window there is ever minimized.
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head_browserAction, head_pageAction

MANIFEST = {
    'browser_specific_settings': {
        'gecko': {
            'id': 'open-popup@tests.mozilla.org',
        },
    },
    'browser_action': {
        'default_popup': 'popup.html',
        'default_area': 'navbar',
    },
    'permissions': ['activeTab'],
}


class BrowserActionOpenPopupWindowIdTest(FirefoxTest):

    def test_01_browserAction_openPopup_window_inactive(self):
        # Test that browserAction.openPopup({windowId}) works with the current window,
        # but rejects for (non-focused) background windows.
        extension = self.load_extension(
            manifest=MANIFEST,
            background=JS('''async function() {
      const readyToOpenPopup = Promise.withResolvers();
      const popupSeenAndClosed = Promise.withResolvers();
      browser.test.onMessage.addListener(msg => {
        if (msg === "readyToOpenPopup") {
          readyToOpenPopup.resolve();
        } else if (msg === "popupSeenAndClosed") {
          popupSeenAndClosed.resolve();
        } else {
          browser.test.fail(`Unexpected message: ${msg}`);
        }
      });
      const [tab] = await browser.tabs.query({
        active: true,
        currentWindow: true,
      });

      // Ensure that awaitExtensionPanel listener is set up before openPopup().
      await readyToOpenPopup.promise;
      browser.test.log("openPopup() should accept windowId for current window");
      await browser.browserAction.openPopup({ windowId: tab.windowId });
      browser.test.sendMessage("awaitPopupSeenAndClosed");
      await popupSeenAndClosed.promise;

      // Open a new window, which puts the current window in the background.
      let foregroundWindowOrTab;
      if (browser.windows) {
        // windows.create() resolves before the window manager activates the
        // new window, which can take a while (e.g. on Wayland).
        let lastFocusedWindowId;
        let onFocusChanged;
        const focusChangedListener = windowId => {
          lastFocusedWindowId = windowId;
          onFocusChanged?.();
        };
        browser.windows.onFocusChanged.addListener(focusChangedListener);
        foregroundWindowOrTab = await browser.windows.create({});
        browser.test.log("Waiting for windows.onFocusChanged to report the new window");
        while (lastFocusedWindowId !== foregroundWindowOrTab.id) {
          await new Promise(resolve => (onFocusChanged = resolve));
        }
        browser.windows.onFocusChanged.removeListener(focusChangedListener);
      } else {
        // Android does not support browser.windows (bug 1817772).
        // Open a tab instead, which results in a new windowId because each tab
        // is currently tied to one window.
        foregroundWindowOrTab = await browser.tabs.create({});
      }

      await browser.test.assertRejects(
        browser.browserAction.openPopup({ windowId: tab.windowId }),
        "Cannot show popup for an inactive window, only for the currently focused window.",
        "openPopup() should be rejected for a background window"
      );

      if (browser.windows) {
        await browser.windows.remove(foregroundWindowOrTab.id);
      } else {
        await browser.tabs.remove(foregroundWindowOrTab.id);
      }
      browser.test.sendMessage("done");
    }'''),
            files={
                'popup.html': '<!DOCTYPE html><meta charset="utf-8">Popup here',
            })

        extension.startup()
        extension.send_message('readyToOpenPopup')
        extension.await_message('awaitPopupSeenAndClosed')
        head_pageAction.await_extension_panel(self, extension)
        head_browserAction.close_browser_action(self, extension)
        extension.send_message('popupSeenAndClosed')
        extension.await_message('done')
        extension.unload()

    def test_03_browserAction_openPopup_invalid_window(self):
        extension = self.load_extension(
            manifest=MANIFEST,
            background=JS('''async function() {
      await browser.test.assertRejects(
        browser.browserAction.openPopup({ windowId: Number.MAX_SAFE_INTEGER }),
        /Invalid window ID/,
        "Should throw for invalid window ID"
      );
      browser.test.notifyPass("invalidWindow");
    }'''))

        extension.startup()
        extension.await_finish('invalidWindow')
        extension.unload()


class BrowserActionOpenPopupMinimizedTest(FirefoxTest):
    wayland = True

    def test_02_browserAction_openPopup_window_minimized(self):
        extension = self.load_extension(
            manifest=MANIFEST,
            background=JS('''async function() {
      const win = await browser.windows.create({});
      await browser.windows.update(win.id, { state: "minimized" });
      await browser.test.assertRejects(
        browser.browserAction.openPopup({ windowId: win.id }),
        "Cannot show popup for an inactive window, only for the currently focused window.",
        "openPopup() should be rejected for a minimized window"
      );
      await browser.windows.remove(win.id);
      browser.test.sendMessage("done");
    }'''))

        extension.startup()
        extension.await_message('done')
        extension.unload()
