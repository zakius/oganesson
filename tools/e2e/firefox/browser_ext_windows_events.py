"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_windows_events.js.

The add-ons' code is Firefox's, as it is. Firefox turns on its pref
extensions.eventPages.enabled; this browser runs event pages without it.
terminateBackground() is the event page stopping when idle, quick with
EVENT_PAGE_ARGS.

When a window closes, the test focuses the window left over, in both tasks:
no window manager does it on the harness's display. The first task waits until
the closed window has left the screen: X11 takes the focus from it only then,
which would come as another focus change.

Left out: assertPersistentListeners(), which reads Gecko's primed listeners."""

from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest
from firefox import head
from harness import wait_for


class WindowsEventsTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)

    def focus_window(self, window_id):
        """focusWindow()."""
        browser = self.browser
        tab = next(target for target in browser.targets() if target['type'] == 'page'
                   and browser.browser_call('Browser.getWindowForTarget',
                                            targetId=target['id'])['windowId'] == window_id)
        browser.browser_call('Target.activateTarget', targetId=tab['id'])

    def test_01_windows_events_not_allowed(self):
        monitor = head.start_incognito_monitor_extension(self)

        extension = self.load_extension(
            manifest={},
            background=JS('''function background() {
    browser.windows.onCreated.addListener(window => {
      browser.test.log(`onCreated: windowId=${window.id}`);

      browser.test.assertTrue(
        Number.isInteger(window.id),
        "Window object's id is an integer"
      );
      browser.test.assertEq(
        "normal",
        window.type,
        "Window object returned with the correct type"
      );
      browser.test.sendMessage("window-created", window.id);
    });

    let lastWindowId;
    browser.windows.onFocusChanged.addListener(async eventWindowId => {
      browser.test.log(
        `onFocusChange: windowId=${eventWindowId} lastWindowId=${lastWindowId}`
      );

      browser.test.assertTrue(
        lastWindowId !== eventWindowId,
        "onFocusChanged fired once for the given window"
      );
      lastWindowId = eventWindowId;

      browser.test.assertTrue(
        Number.isInteger(eventWindowId),
        "windowId is an integer"
      );
      let window = await browser.windows.getLastFocused();
      browser.test.sendMessage("window-focus-changed", {
        winId: eventWindowId,
        lastFocusedWindowId: window.id,
      });
    });

    browser.windows.onRemoved.addListener(windowId => {
      browser.test.log(`onRemoved: windowId=${windowId}`);

      browser.test.assertTrue(
        Number.isInteger(windowId),
        "windowId is an integer"
      );
      browser.test.sendMessage("window-removed", windowId);
      browser.test.notifyPass("windows.events");
    });

    browser.test.sendMessage("ready", browser.windows.WINDOW_ID_NONE);
  }'''),
            incognito_override='spanning')

        extension.startup()
        window_id_none = extension.await_message('ready')

        def await_focus_changed():
            window_info = extension.await_message('window-focus-changed')
            if window_info['winId'] == window_id_none:
                # Ignoring a superfluous WINDOW_ID_NONE (blur) event.
                window_info = extension.await_message('window-focus-changed')
            self.is_(window_info['winId'], window_info['lastFocusedWindowId'],
                     'Last focused window has the correct id')
            return window_info['winId']

        current_window, = head.window_ids(self)

        # Create browser window 1
        win1 = head.open_new_browser_window(self)
        win1_id = extension.await_message('window-created')
        self.is_(win1_id, win1, 'Got created event for the correct window ID.')

        self.is_(await_focus_changed(), win1_id,
                 'Got focus change event for the correct window ID.')

        # Create browser window 2
        # Not head.open_private_window(), whose Browser.key() may focus the
        # test's first window before.
        before = head.window_ids(self)
        self.browser.xdotool('key', 'ctrl+shift+n')
        win2, = wait_for(lambda: [window for window in head.window_ids(self)
                                  if window not in before], what='the private window')
        win2_id = extension.await_message('window-created')

        self.is_(await_focus_changed(), win2_id,
                 'Got focus change event for the correct window ID.')

        # Focus browser window 1
        self.focus_window(win1)

        self.is_(await_focus_changed(), win1_id,
                 'Got focus change event for the correct window ID.')

        # Close browser window 2
        head.close_window(self, win2)

        self.is_(extension.await_message('window-removed'), win2_id,
                 'Got removed event for the correct window ID.')

        # Close browser window 1
        on_screen = len(head.screen_windows(self))
        head.close_window(self, win1)
        wait_for(lambda: len(head.screen_windows(self)) < on_screen,
                 what='the closed window to leave the screen')

        self.focus_window(current_window)

        self.is_(extension.await_message('window-removed'), win1_id,
                 'Got removed event for the correct window ID.')

        self.is_(await_focus_changed(), current_window,
                 'Got focus change event for the correct window ID.')

        extension.await_finish('windows.events')
        # A superfluous WINDOW_ID_NONE (blur) event can also come last.
        extension.flush()
        extension.messages[:] = [
            message for message in extension.messages
            if message[0] != 'window-focus-changed' or message[1]['winId'] != window_id_none]
        extension.unload()
        monitor.unload()

    def test_02_windows_event_page(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'eventpage@windows'}},
                'background': {'persistent': False},
            },
            background=JS('''function background() {
      let removed;
      browser.windows.onCreated.addListener(window => {
        browser.test.sendMessage("onCreated", window.id);
      });
      browser.windows.onRemoved.addListener(wid => {
        removed = wid;
        browser.test.sendMessage("onRemoved", wid);
      });
      browser.windows.onFocusChanged.addListener(wid => {
        if (wid != browser.windows.WINDOW_ID_NONE && wid != removed) {
          browser.test.sendMessage("onFocusChanged", wid);
        }
      });
      browser.test.sendMessage("ready");
    }'''))

        extension.startup()
        extension.await_message('ready')

        # test events waken background
        extension.terminate_background()

        old_window, = head.window_ids(self)
        win = head.open_new_browser_window(self)

        extension.await_message('ready')
        window_id = extension.await_message('onCreated')
        # focus returns the new window
        focused_id = extension.await_message('onFocusChanged')
        self.is_(focused_id, window_id, 'new window was focused')
        extension.terminate_background()

        head.close_window(self, win)
        self.focus_window(old_window)
        extension.await_message('ready')
        removed_id = extension.await_message('onRemoved')
        self.is_(removed_id, window_id, 'window was removed')
        # focus returns the window focus was passed to
        focused_id = extension.await_message('onFocusChanged')
        self.check(focused_id != window_id, 'old window was focused')

        extension.unload()
