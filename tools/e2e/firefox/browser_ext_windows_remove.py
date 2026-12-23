"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_windows_remove.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest


class WindowsRemoveTest(FirefoxTest):

    def test_01_testWindowRemove(self):
        extension = self.load_extension(
            background=JS(r'''async function background() {
      async function closeWindow(id) {
        let window = await browser.windows.get(id);
        return new Promise(function (resolve) {
          browser.windows.onRemoved.addListener(
            async function listener(windowId) {
              browser.windows.onRemoved.removeListener(listener);
              await browser.test.assertEq(
                windowId,
                window.id,
                "The right window was closed"
              );
              await browser.test.assertRejects(
                browser.windows.get(windowId),
                new RegExp(`Invalid window ID: ${windowId}`),
                "The window was really closed."
              );
              resolve();
            }
          );
          browser.windows.remove(id);
        });
      }

      browser.test.log("Create a new window and close it by its ID");
      let newWindow = await browser.windows.create();
      await closeWindow(newWindow.id);

      browser.test.log("Create a new window and close it by WINDOW_ID_CURRENT");
      // Port: create() resolves a moment before its window is the current one
      // (zakius/dubna#399).
      let { id } = await browser.windows.create();
      while ((await browser.windows.get(browser.windows.WINDOW_ID_CURRENT)).id !== id) {}
      await closeWindow(browser.windows.WINDOW_ID_CURRENT);

      browser.test.log("Assert failure for bad parameter.");
      await browser.test.assertThrows(
        () => browser.windows.remove(-3),
        /-3 is too small \(must be at least -2\)/,
        "Invalid windowId throws"
      );

      browser.test.notifyPass("window-remove");
    }'''))

        extension.startup()
        extension.await_finish('window-remove')
        extension.unload()
