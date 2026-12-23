"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_windows_create_params.js.

The add-ons' code is Firefox's, as it is. A window's position and size are
those it has on the screen (window.screenX and its siblings in Firefox); the
test runs on X11 without a window manager, so a window has no decorations of
another program and its size is the one asked for, inside and out.

Left out of testWindowCreateFocused: Firefox's console warning that it can't
open an inactive window, since this browser can."""

from extension_test_utils import JS, FirefoxTest
from firefox import head


class WindowsCreateParamsTest(FirefoxTest):
    wayland = False

    # Tests that incompatible parameters can't be used together.
    def test_01_testWindowCreateParams(self):
        extension = self.load_extension(
            background=JS('''async function background() {
      try {
        for (let state of ["minimized", "maximized", "fullscreen"]) {
          for (let param of ["left", "top", "width", "height"]) {
            let expected = `"state": "${state}" may not be combined with "left", "top", "width", or "height"`;

            await browser.test.assertRejects(
              browser.windows.create({ state, [param]: 100 }),
              RegExp(expected),
              `Got expected error from create(${param}=100)`
            );
          }
        }

        browser.test.notifyPass("window-create-params");
      } catch (e) {
        browser.test.fail(`${e} :: ${e.stack}`);
        browser.test.notifyFail("window-create-params");
      }
    }'''))

        extension.startup()
        extension.await_finish('window-create-params')
        extension.unload()

    # We do not support the focused param, however we do not want
    # to fail despite an error when it is passed.  This provides
    # better code level compatibility with chrome.
    def test_02_testWindowCreateFocused(self):
        extension = self.load_extension(
            background=JS('''async function background() {
      async function doWaitForWindow(createOpts, resolve) {
        let created;
        browser.windows.onFocusChanged.addListener(
          async function listener(wid) {
            if (wid == browser.windows.WINDOW_ID_NONE) {
              return;
            }
            let win = await created;
            if (win.id !== wid) {
              return;
            }
            browser.windows.onFocusChanged.removeListener(listener);
            // update the window object
            let window = await browser.windows.get(wid);
            resolve(window);
          }
        );
        created = browser.windows.create(createOpts);
      }
      async function awaitNewFocusedWindow(createOpts) {
        return new Promise(resolve => {
          // eslint doesn't like an async promise function, so
          // we need to wrap it like this.
          doWaitForWindow(createOpts, resolve);
        });
      }
      try {
        let window = await awaitNewFocusedWindow({});
        browser.test.assertEq(
          window.focused,
          true,
          "window is focused without focused param"
        );
        browser.test.log("removeWindow");
        await browser.windows.remove(window.id);
        window = await awaitNewFocusedWindow({ focused: true });
        browser.test.assertEq(
          window.focused,
          true,
          "window is focused with focused: true"
        );
        browser.test.log("removeWindow");
        await browser.windows.remove(window.id);
        window = await awaitNewFocusedWindow({ focused: false });
        browser.test.assertEq(
          window.focused,
          true,
          "window is focused with focused: false"
        );
        browser.test.log("removeWindow");
        await browser.windows.remove(window.id);
        browser.test.notifyPass("window-create-params");
      } catch (e) {
        browser.test.fail(`${e} :: ${e.stack}`);
        browser.test.notifyFail("window-create-params");
      }
    }'''))

        extension.startup()
        extension.await_finish('window-create-params')
        extension.unload()

    def test_03_testPopupTypeWithDimension(self):
        extension = self.load_extension(
            background=JS('''async function background() {
      await browser.windows.create({
        type: "popup",
        left: 123,
        top: 123,
        width: 151,
        height: 152,
      });
      await browser.windows.create({
        type: "popup",
        left: 123,
        width: 152,
        height: 153,
      });
      await browser.windows.create({
        type: "popup",
        top: 123,
        width: 153,
        height: 154,
      });
      await browser.windows.create({
        type: "popup",
        left: screen.availWidth * 100,
        top: screen.availHeight * 100,
        width: 154,
        height: 155,
      });
      await browser.windows.create({
        type: "popup",
        left: -screen.availWidth * 100,
        top: -screen.availHeight * 100,
        width: 155,
        height: 156,
      });
      browser.test.sendMessage("windows-created");
    }'''))

        page = self.open_tab('about:blank')
        screen = page.eval(
            '[screen.availLeft, screen.availTop, screen.availWidth, screen.availHeight]')
        self.browser.close_target(page)

        base_window = head.open_new_browser_window(self)
        self.addCleanup(head.close_window, self, base_window)
        self.browser.browser_call('Browser.setWindowBounds', windowId=base_window,
                                  bounds={'left': 50, 'top': 50, 'width': 150, 'height': 150})
        before = head.screen_windows(self)

        extension.startup()
        extension.await_message('windows-created')
        extension.unload()

        # They stay open until the browser stops: the test is the file's last.
        rects = [rect for window, rect in sorted(head.screen_windows(self).items())
                 if window not in before]
        self.assertEqual(len(rects), 5, 'the add-on opened its windows')
        base = head.window_bounds(self, base_window)

        offset_from_base = 10
        self.is_(
            [(rect['left'], rect['top']) for rect in rects[:3]],
            [
                (123, 123),
                # Missing top should be +10 from the last browser window.
                (123, base['top'] + offset_from_base),
                # Missing left should be +10 from the last browser window.
                (base['left'] + offset_from_base, 123),
            ],
            'expected popup type windows are opened at given coordinates')

        self.is_([(rect['width'], rect['height']) for rect in rects[:3]],
                 [(151, 152), (152, 153), (153, 154)],
                 'expected popup type windows are opened with given size')

        # The windows sent far off the screen's right bottom corner and its
        # left top corner stay on it.
        left, top, width, height = screen
        bottom_right, top_left = rects[3], rects[4]
        self.check(top_left['top'] >= top, 'Dimension must be inside, top')
        self.check(top_left['left'] >= left, 'Dimension must be inside, left')
        self.check(bottom_right['top'] + bottom_right['height'] <= top + height,
                   'Dimension must be inside, bottom')
        self.check(bottom_right['left'] + bottom_right['width'] <= left + width,
                   'Dimension must be inside, right')
