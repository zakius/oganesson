"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_windows_onFocusChanged.js.

The add-on's code is Firefox's, as it is. The non-browser window, an XUL
document of Firefox's, is the browser's task manager here, which Shift+Escape
opens. It stays open until the browser stops.

Left out: test_simulate_onFocusChanged_with_non_browser_window, which calls
the blur listener of Gecko's windowTracker itself."""

from extension_test_utils import JS, FirefoxTest


class WindowsOnFocusChangedTest(FirefoxTest):

    # Regression test for bug 1634240 : When onFocusChanged is fired, and a
    # non-browser window has focus when the focus() or blur() event is processed,
    # then onFocusChanged should not report that non-browser window.
    def test_01_onFocusChanged_when_open_non_browser_window(self):
        extension = self.load_extension(
            background=JS('''function background() {
    let winIdPromise;
    let seenWindowId = false;
    browser.windows.onFocusChanged.addListener(async windowId => {
      let initialWindowId = await winIdPromise;
      if (!seenWindowId) {
        if (windowId === -1) {
          // -1 may fire when transitioning between windows.
          browser.test.log("Ignore windowId -1 from switch to initial window");
          return;
        }
        browser.test.assertEq(initialWindowId, windowId, "Got initial window");
        seenWindowId = true;
      }
      browser.test.log(`onFocusChange: windowId=${windowId}`);
      browser.test.sendMessage("onFocusChanged", windowId);
    });
    browser.test.onMessage.addListener(async msg => {
      browser.test.assertEq("closeWindow", msg, "expected message");
      await browser.windows.remove(await winIdPromise);
      browser.test.sendMessage("done");
    });
    winIdPromise = browser.windows.create({}).then(win => win.id);
    winIdPromise.then(windowId =>
      browser.test.sendMessage("initialWindow", windowId)
    );
  }'''))
        extension.startup()
        initial_window_id = extension.await_message('initialWindow')
        focused_window_id = extension.await_message('onFocusChanged')
        self.is_(initial_window_id, focused_window_id, 'New browser window has focus')

        # Not Browser.key(), which may focus the test's first window before.
        self.browser.xdotool('key', 'shift+Escape')
        self.browser.wait_view('TaskManagerView')

        new_focused_window_id = extension.await_message('onFocusChanged')
        self.is_(new_focused_window_id, -1, 'After losing focus, windowId is -1')

        extension.send_message('closeWindow')
        extension.await_message('done')

        extension.unload()
