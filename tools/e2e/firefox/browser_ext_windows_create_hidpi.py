"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_windows_create_hidpi.js.

The add-on's code is Firefox's, as it is. The hidpi monitor, Firefox's pref
layout.css.devPixelsPerPx at 3, is --force-device-scale-factor=3 here. The
test runs on X11, where a window has a position."""

import json

from extension_test_utils import FREE_WINDOWS_ARGS, JS, FirefoxTest


class WindowsCreateHidpiTest(FirefoxTest):
    wayland = False
    browser_args = (*FirefoxTest.browser_args, *FREE_WINDOWS_ARGS,
                    '--force-device-scale-factor=3')

    # Regression test for https://bugzilla.mozilla.org/show_bug.cgi?id=1982177
    # top/left in windows.create() (and windows.update()) should roundtrip, even
    # on hidpi screens (where desktop pixels differ from CSS pixels).
    def test_01_windows_create_update_roundtrip_top_and_left(self):
        extension = self.load_extension(
            manifest={
                'description': json.dumps({
                    'isWayland': False,
                }),
            },
            background=JS('''async function background() {
      const { isWayland } = JSON.parse(
        browser.runtime.getManifest().description
      );

      function assertDimension(expected, actual, description) {
        if (isWayland) {
          // TODO bug 1989539: Wayland has no request to position a toplevel, so
          // where the window ends up, and what gets reported back, is up to the
          // compositor. Some report 0, some report what was asked for, so there
          // is no value we can assert here that holds everywhere. Log what we
          // got instead.
          browser.test.log(
            `Not checked on Wayland: ${description} (expected ${expected}, got ${actual})`
          );
          return;
        }
        // The returned left/top are window.screenX/screenY (CSS pixels) and
        // must match the request (allowing 1px for rounding).
        browser.test.assertTrue(
          Math.abs(expected - actual) <= 1,
          `${description}: Expected ${expected}, got ${actual}`
        );
      }
      let win = await browser.windows.create({
        type: "popup",
        top: 30,
        left: 60,
        width: 90,
        height: 120,
      });

      async function waitForWinCondition(condition, message) {
        for (let i = 0; i < 100 && !condition(win); ++i) {
          browser.test.log(`${message} (${i})`);
          // eslint-disable-next-line mozilla/no-arbitrary-setTimeout
          await new Promise(r => setTimeout(r, 50));
          win = await browser.windows.get(win.id);
        }
      }

      // On X11, right after the window is mapped, the window manager may not
      // have placed its frame yet, and the window is reported at 0,0 until it
      // does.
      if (!isWayland) {
        await waitForWinCondition(
          w => w.left !== 0 || w.top !== 0,
          "Waiting for the window to be placed"
        );
      }

      assertDimension(30, win.top, "windows.create() preserves top");
      assertDimension(60, win.left, "windows.create() preserves left");

      win = await browser.windows.update(win.id, {
        top: 60,
        left: 30,
      });

      // moveTo() may be applied asynchronously, e.g. with on Linux / X11. So
      // we wait a bit.
      await waitForWinCondition(
        w => w.left !== 60,
        "Waiting for internal moveTo() to be applied"
      );

      assertDimension(60, win.top, "windows.update() preserves top");
      assertDimension(30, win.left, "windows.update() preserves left");

      await browser.windows.remove(win.id);

      browser.test.sendMessage("done");
    }'''))

        extension.startup()
        extension.await_message('done')
        extension.unload()
