"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_windows_update.js.

The add-ons' code is Firefox's, as it is. testWindowUpdate, the window's
states, runs on Wayland (labwc), in a class of its own: the harness's X11
display has no window manager, so no window there is ever minimized, maximized
or fullscreen. As in Firefox, the add-on doesn't minimize the window on
Wayland. The other tasks, focus and position, run on X11, where a window has
a position.

A window's state is the one DevTools gives, its position the one it has on the
screen, and the focused window is the one that has the X11 focus: a new
window's page doesn't have it while its address bar does."""
""

import json
import subprocess

from extension_test_utils import JS, FirefoxTest
from firefox import head
from harness import Page, wait_for

STATES = {
    'STATE_NORMAL': 'normal',
    'STATE_MAXIMIZED': 'maximized',
    'STATE_MINIMIZED': 'minimized',
    'STATE_FULLSCREEN': 'fullscreen',
}


class WindowsUpdateTest(FirefoxTest):
    wayland = False
    window_flags = False

    def test_01_focused(self):
        window1 = Page(next(target for target in self.browser.targets()
                            if target['type'] == 'page'))
        x11_window1, = head.screen_windows(self)
        window2 = head.open_new_browser_window(self)

        extension = self.load_extension(
            background=JS('''function () {
      browser.windows.getAll(undefined, function (wins) {
        browser.test.assertEq(wins.length, 2, "should have two windows");

        // Sort the unfocused window to the lower index.
        wins.sort(function (win1, win2) {
          if (win1.focused === win2.focused) {
            return 0;
          }

          return win1.focused ? 1 : -1;
        });

        browser.windows.update(wins[0].id, { focused: true }, function () {
          browser.test.sendMessage("check");
        });
      });
    }'''))

        extension.startup()
        extension.await_message('check')

        def focused():
            return int(subprocess.run(['xdotool', 'getwindowfocus'], env=self.browser.env(),
                                      capture_output=True, text=True, check=True).stdout)
        wait_for(lambda: focused() == x11_window1,
                 what='the correct window to be focused')
        window1.close()

        extension.unload()

        head.close_window(self, window2)

    def test_03_drawAttention(self):
        window2 = head.open_new_browser_window(self)

        extension = self.load_extension(
            background=JS('''function () {
      browser.windows.getAll(undefined, function (wins) {
        browser.test.assertEq(wins.length, 2, "should have two windows");

        let unfocused = wins.find(win => !win.focused);
        browser.windows.update(
          unfocused.id,
          { drawAttention: true },
          function () {
            browser.test.sendMessage("check");
          }
        );
      });
    }'''))

        extension.startup()
        extension.await_message('check')

        extension.unload()

        head.close_window(self, window2)

    # Tests that incompatible parameters can't be used together.
    def test_04_testWindowUpdateParams(self):
        extension = self.load_extension(
            background=JS('''async function background() {
      try {
        for (let state of ["minimized", "maximized", "fullscreen"]) {
          for (let param of ["left", "top", "width", "height"]) {
            let expected = `"state": "${state}" may not be combined with "left", "top", "width", or "height"`;

            let windowId = browser.windows.WINDOW_ID_CURRENT;
            await browser.test.assertRejects(
              browser.windows.update(windowId, { state, [param]: 100 }),
              RegExp(expected),
              `Got expected error for create(${param}=100`
            );
          }
        }

        browser.test.notifyPass("window-update-params");
      } catch (e) {
        browser.test.fail(`${e} :: ${e.stack}`);
        browser.test.notifyFail("window-update-params");
      }
    }'''))

        extension.startup()
        extension.await_finish('window-update-params')
        extension.unload()

    def test_05_testPositionBoundaryCheck(self):
        extension = self.load_extension(
            background=JS('''async function background() {
      function waitMessage() {
        return new Promise(resolve => {
          const onMessage = message => {
            if (message == "continue") {
              browser.test.onMessage.removeListener(onMessage);
              resolve();
            }
          };
          browser.test.onMessage.addListener(onMessage);
        });
      }
      const win = await browser.windows.create({
        type: "popup",
        left: 50,
        top: 50,
        width: 150,
        height: 150,
      });
      await browser.test.sendMessage("ready");
      await waitMessage();
      await browser.windows.update(win.id, {
        left: 123,
        top: 123,
      });
      await browser.test.sendMessage("regular");
      await waitMessage();
      await browser.windows.update(win.id, {
        left: 234,
      });
      await browser.test.sendMessage("only-left");
      await waitMessage();
      await browser.windows.update(win.id, {
        top: 234,
      });
      await browser.test.sendMessage("only-top");
      await waitMessage();
      await browser.windows.update(win.id, {
        left: screen.availWidth * 100,
        top: screen.availHeight * 100,
      });
      await browser.test.sendMessage("too-large");
      await waitMessage();
      await browser.windows.update(win.id, {
        left: -screen.availWidth * 100,
        top: -screen.availHeight * 100,
      });
      await browser.test.sendMessage("too-small");
    }'''))

        page = self.open_tab('about:blank')
        left, top, width, height = page.eval(
            '[screen.availLeft, screen.availTop, screen.availWidth, screen.availHeight]')
        self.browser.close_target(page)

        before = head.screen_windows(self)
        extension.startup()

        extension.await_message('ready')
        # It stays open until the browser stops: the test is the class's last.
        win = max(wait_for(lambda: head.screen_windows(self).keys() - before.keys(),
                           what='the popup window'))

        def bounds():
            return head.screen_windows(self)[win]

        def check_position(x, y, description):
            def position():
                return bounds()['left'], bounds()['top']
            try:
                wait_for(lambda: position() == (x, y), timeout=5, what=description)
            except AssertionError:
                pass  # The check below says where the window ended up.
            self.is_(position(), (x, y), description)

        extension.send_message('continue')
        extension.await_message('regular')
        check_position(123, 123, 'window is placed at the given coordinates')
        extension.send_message('continue')
        extension.await_message('only-left')
        check_position(234, 123, 'updating only left keeps top')
        extension.send_message('continue')
        extension.await_message('only-top')
        check_position(234, 234, 'updating only top keeps left')

        extension.send_message('continue')
        extension.await_message('too-large')
        rect = bounds()
        self.check(rect['left'] + rect['width'] <= left + width,
                   'Dimension must be inside, right')
        self.check(rect['top'] + rect['height'] <= top + height,
                   'Dimension must be inside, bottom')

        extension.send_message('continue')
        extension.await_message('too-small')
        rect = bounds()
        self.check(rect['top'] >= top, 'Dimension must be inside, top')
        self.check(rect['left'] >= left, 'Dimension must be inside, left')

        extension.unload()


class WindowsUpdateStateTest(FirefoxTest):
    wayland = True

    def test_02_testWindowUpdate(self):
        extension = self.load_extension(
            manifest={
                'description': json.dumps({
                    'isWayland': True,
                }),
            },
            background=JS('''async function background() {
      const { isWayland } = JSON.parse(
        browser.runtime.getManifest().description
      );
      let _checkWindowPromise;
      let _sizeReachedPromise;
      browser.test.onMessage.addListener(msg => {
        if (msg == "checked-window") {
          _checkWindowPromise.resolve();
          _checkWindowPromise = null;
        } else if (msg == "size-reached") {
          _sizeReachedPromise.resolve();
          _sizeReachedPromise = null;
        }
      });

      function waitForSize(expected) {
        return new Promise(resolve => {
          _sizeReachedPromise = { resolve };
          browser.test.sendMessage("wait-for-size", expected);
        });
      }

      let os;
      function checkWindow(expected) {
        return new Promise(resolve => {
          _checkWindowPromise = { resolve };
          browser.test.sendMessage("check-window", expected);
        });
      }

      let currentWindowId;
      async function updateWindow(windowId, params, expected, otherChecks) {
        let window = await browser.windows.update(windowId, params);

        browser.test.assertEq(
          currentWindowId,
          window.id,
          "Expected WINDOW_ID_CURRENT to refer to the same window"
        );
        for (let key of Object.keys(params)) {
          if (key == "state" && os == "mac" && params.state == "normal") {
            // OS-X doesn't have a hard distinction between "normal" and
            // "maximized" states.
            browser.test.assertTrue(
              window.state == "normal" || window.state == "maximized",
              `Expected window.state (currently ${window.state}) to be "normal" but will accept "maximized"`
            );
          } else {
            browser.test.assertEq(
              params[key],
              window[key],
              `Got expected value for window.${key}`
            );
          }
        }
        if (otherChecks) {
          if (os == "linux") {
            // Window managers apply the geometry of a restored size mode in
            // several steps, so windows.update() can resolve part-way through
            // one. Wait for the size the window is restoring to, rather than
            // asserting on the first value we see. A window manager that never
            // gets there, a tiling one for instance, fails this by timing out.
            await waitForSize(otherChecks);
            window = await browser.windows.get(windowId);
          }
          for (let key of Object.keys(otherChecks)) {
            browser.test.assertEq(
              otherChecks[key],
              window[key],
              `Got expected value for window.${key}`
            );
          }
        }

        return checkWindow(expected);
      }

      try {
        let windowId = browser.windows.WINDOW_ID_CURRENT;

        ({ os } = await browser.runtime.getPlatformInfo());

        let window = await browser.windows.getCurrent();
        currentWindowId = window.id;

        // The browser window does not necessarily start out in the "normal"
        // state: browser-init.js maximizes it on new profiles whenever 90% of
        // the available screen size is smaller than 1280x1040. Make sure we are
        // in the "normal" state before recording the size, otherwise we would
        // be recording the maximized size and then expect the window to be
        // restored to it.
        await browser.windows.update(windowId, { state: "normal" });
        window = await browser.windows.getCurrent();

        // Store current, "normal" width and height to compare against
        // window width and height after updating to "normal" state.
        let normalWidth = window.width;
        let normalHeight = window.height;

        await updateWindow(
          windowId,
          { state: "maximized" },
          { state: "STATE_MAXIMIZED" }
        );
        await updateWindow(
          windowId,
          { state: "normal" },
          { state: "STATE_NORMAL" },
          { width: normalWidth, height: normalHeight }
        );
        // TODO bug 2063202: Wayland has no way of telling us that a toplevel
        // has been minimized, so the minimized state is never reported there.
        if (!isWayland) {
          await updateWindow(
            windowId,
            { state: "minimized" },
            { state: "STATE_MINIMIZED" }
          );
          await updateWindow(
            windowId,
            { state: "normal" },
            { state: "STATE_NORMAL" },
            { width: normalWidth, height: normalHeight }
          );
        }
        await updateWindow(
          windowId,
          { state: "fullscreen" },
          { state: "STATE_FULLSCREEN" }
        );
        await updateWindow(
          windowId,
          { state: "normal" },
          { state: "STATE_NORMAL" },
          { width: normalWidth, height: normalHeight }
        );

        browser.test.notifyPass("window-update");
      } catch (e) {
        browser.test.fail(`${e} :: ${e.stack}`);
        browser.test.notifyFail("window-update");
      }
    }'''))

        window, = head.window_ids(self)

        def check_window(expected):
            state = STATES[expected['state']]
            bounds = head.wait_window_bounds(self, window, {'windowState': state})
            self.is_(bounds['windowState'], state,
                     f'Expected window state to be {expected["state"]}')
            extension.send_message('checked-window')

        def wait_for_size(expected):
            head.wait_window_bounds(self, window, expected)
            extension.send_message('size-reached')

        extension.on_message('check-window', check_window)
        extension.on_message('wait-for-size', wait_for_size)

        extension.startup()
        extension.await_finish('window-update')
        extension.unload()
