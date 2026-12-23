"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_background_canvas.html.

The add-on's code is Firefox's, as it is.
"""

from extension_test_utils import JS, FirefoxTest


class BackgroundCanvasTest(FirefoxTest):

    def test_01_background_canvas(self):
        extension = self.load_extension(background=JS('''
  function background() {
    try {
      let canvas = document.createElement("canvas");

      let context = canvas.getContext("2d");

      // This ensures that we have a working PresShell, and can successfully
      // calculate font metrics.
      context.font = "8pt fixed";

      browser.test.notifyPass("background-canvas");
    } catch (e) {
      browser.test.fail(`Error: ${e} :: ${e.stack}`);
      browser.test.notifyFail("background-canvas");
    }
  }
'''))

        extension.startup()
        extension.await_finish('background-canvas')
        extension.unload()
