"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_windows_incognito.js.

The add-on's code is Firefox's, as it is. getIncognitoWindow() is head's
get_incognito_window()."""

from extension_test_utils import JS, FirefoxTest
from firefox import head

URL = f'{head.BASE}file_iframe_document.html'


class WindowsIncognitoTest(FirefoxTest):
    hosts = ('mochi.test',)
    routes = {
        '/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>mochitest index /</title><p>index'),
        f'{head.DIR}file_iframe_document.html': (200, {'Content-Type': 'text/html'}, b'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title></title>
</head>
<body>
  <iframe src="/"></iframe>
  <iframe src="about:blank"></iframe>
</body>
</html>
'''),
    }

    def test_01_test_window_incognito(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['http://mochi.test/'],
            },
            background=JS('''function background() {
      let lastFocusedWindowId = null;
      // Catch focus change events to power the test below.
      browser.windows.onFocusChanged.addListener(
        function listener(eventWindowId) {
          lastFocusedWindowId = eventWindowId;
          browser.windows.onFocusChanged.removeListener(listener);
        }
      );

      browser.test.onMessage.addListener(async pbw => {
        browser.test.assertEq(
          browser.windows.WINDOW_ID_NONE,
          lastFocusedWindowId,
          "Focus on private window sends the event, but doesn't reveal windowId (without permissions)"
        );

        await browser.test.assertRejects(
          browser.windows.get(pbw.windowId),
          /Invalid window ID/,
          "should not be able to get incognito window"
        );
        await browser.test.assertRejects(
          browser.windows.remove(pbw.windowId),
          /Invalid window ID/,
          "should not be able to remove incognito window"
        );
        await browser.test.assertRejects(
          browser.windows.getCurrent(),
          /Invalid window/,
          "should not be able to get incognito top window"
        );
        await browser.test.assertRejects(
          browser.windows.getLastFocused(),
          /Invalid window/,
          "should not be able to get incognito focused window"
        );
        await browser.test.assertRejects(
          browser.windows.create({ incognito: true }),
          /Extension does not have permission for incognito mode/,
          "should not be able to create incognito window"
        );
        await browser.test.assertRejects(
          browser.windows.update(pbw.windowId, { focused: true }),
          /Invalid window ID/,
          "should not be able to update incognito window"
        );

        let windows = await browser.windows.getAll();
        browser.test.assertEq(
          1,
          windows.length,
          "unable to get incognito window"
        );

        browser.test.notifyPass("pass");
      });
    }'''))

        extension.startup()

        # The tests expect the incognito window to be
        # created after the extension is started, so think
        # carefully when moving this line.
        win, details = head.get_incognito_window(self, URL)

        extension.send_message(details)
        extension.await_finish('pass')
        head.close_window(self, head.window_of(self, win))
        extension.unload()
