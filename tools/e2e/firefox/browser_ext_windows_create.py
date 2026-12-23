"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_windows_create.js.

The add-on's code is Firefox's, as it is. The test runs on Wayland (labwc):
the harness's X11 display has no window manager, so no window there is ever
minimized, maximized or fullscreen. The state of the new window is the one
that DevTools gives.

Left out: the popup's chromeFlags, Gecko's own. Its popup-window attributes
and the #nav-bar they hide are the toolbar with the app menu's button here,
which a popup doesn't have."""

from extension_test_utils import JS, FirefoxTest
from firefox import head
from harness import wait_for

STATES = {
    'STATE_MAXIMIZED': 'maximized',
    'STATE_MINIMIZED': 'minimized',
    'STATE_FULLSCREEN': 'fullscreen',
}


class WindowsCreateTest(FirefoxTest):
    wayland = True

    def test_01_testWindowCreate(self):
        extension = self.load_extension(
            background=JS('''async function background() {
      let _checkWindowPromise;
      browser.test.onMessage.addListener(msg => {
        if (msg == "checked-window") {
          _checkWindowPromise.resolve();
          _checkWindowPromise = null;
        }
      });

      let os;

      function checkWindow(expected) {
        return new Promise(resolve => {
          _checkWindowPromise = { resolve };
          browser.test.sendMessage("check-window", expected);
        });
      }

      async function createWindow(params, expected, keep = false) {
        let window = await browser.windows.create(...params);
        // params is null when testing create without createData
        params = params[0] || {};

        // Prevent frequent intermittent failures on macos where the newly created window
        // may have not always got into the fullscreen state before browser.window.create
        // resolves the windows details.
        if (
          os === "mac" &&
          params.state === "fullscreen" &&
          window.state !== params.state
        ) {
          browser.test.log(
            "Wait for window.state for the newly create window to be set to fullscreen"
          );
          while (window.state !== params.state) {
            window = await browser.windows.get(window.id, { populate: true });
          }
          browser.test.log(
            "Newly created browser window got into fullscreen state"
          );
        }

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

        browser.test.assertEq(
          1,
          window.tabs.length,
          "tabs property got populated"
        );

        await checkWindow(expected);
        if (keep) {
          return window;
        }

        if (params.state == "fullscreen" && os == "win") {
          // FIXME: Closing a fullscreen window causes a window leak in
          // Windows tests.
          await browser.windows.update(window.id, { state: "normal" });
        }
        await browser.windows.remove(window.id);
      }

      try {
        ({ os } = await browser.runtime.getPlatformInfo());

        // Set the current window to state: "normal" because the test is failing on Windows
        // where the current window is maximized.
        let currentWindow = await browser.windows.getCurrent();
        await browser.windows.update(currentWindow.id, { state: "normal" });

        await createWindow([], { state: "STATE_NORMAL" });
        await createWindow([{ state: "maximized" }], {
          state: "STATE_MAXIMIZED",
        });
        await createWindow([{ state: "minimized" }], {
          state: "STATE_MINIMIZED",
        });
        await createWindow([{ state: "normal" }], {
          state: "STATE_NORMAL",
          popupWindow: false,
        });
        await createWindow([{ state: "fullscreen" }], {
          state: "STATE_FULLSCREEN",
        });

        let window = await createWindow(
          [{ type: "popup" }],
          {
            popupWindow: true,
            chromeFlags: [
              "CHROME_OPENAS_DIALOG",
              "CHROME_SUPPRESS_INITIAL_FULLSCREEN",
            ],
          },
          true
        );

        let tabs = await browser.tabs.query({
          windowType: "popup",
          active: true,
        });

        browser.test.assertEq(1, tabs.length, "Expected only one popup");
        browser.test.assertEq(
          window.id,
          tabs[0].windowId,
          "Expected new window to be returned in query"
        );

        await browser.windows.remove(window.id);

        browser.test.notifyPass("window-create");
      } catch (e) {
        browser.test.fail(`${e} :: ${e.stack}`);
        browser.test.notifyFail("window-create");
      }
    }'''))

        def check_window(expected):
            latest_window = head.window_ids(self)[-1]

            state = expected.get('state')
            if state == 'STATE_NORMAL':
                window_state = head.window_bounds(self, latest_window)['windowState']
                self.check(window_state in ('normal', 'maximized'),
                           f'Expected windowState (currently {window_state}) to be STATE_NORMAL '
                           'but will accept STATE_MAXIMIZED')
            elif state:
                bounds = head.wait_window_bounds(self, latest_window,
                                                 {'windowState': STATES[state]})
                self.is_(bounds['windowState'], STATES[state],
                         f'Expected window state to be {state}')

            popup_window = expected.get('popupWindow')
            if popup_window is not None:
                # The test's own window has a toolbar, and so has a new window
                # that isn't a popup.
                toolbars = 1 if popup_window else 2
                wait_for(lambda: sum(view.visible for view in
                                     self.browser.views('BrowserAppMenuButton')) == toolbars,
                         what=f'{toolbars} windows with a toolbar')

            extension.send_message('checked-window')

        extension.on_message('check-window', check_window)

        extension.startup()
        extension.await_finish('window-create')
        extension.unload()
