"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_windows.js.

The add-ons' code is Firefox's, as it is. The test's own reading of a
window's title is the title that the window has on the screen, its X11 name.
Here a window's title is the page's title and then the browser's name, as in
Firefox."""

import subprocess

from extension_test_utils import JS, FirefoxTest
from firefox import head
from harness import wait_for

HTML = {'Content-Type': 'text/html'}

PREFACE1 = 'My prefix1 - '
PREFACE2 = 'My prefix2 - '
START_URL = f'http://example.com{head.DIR}file_dummy.html'
START_TITLE = 'Dummy test page'
NEW_URL = f'http://example.com{head.DIR}file_title.html'
NEW_TITLE = 'Different title test page'


class WindowsTest(FirefoxTest):
    hosts = ('example.com',)
    # Chromium's HTTPS-Upgrades would try https://example.com/ first.
    prefs = {'https_upgrades': {'policy': {'upgrades_enabled': False}}}
    routes = {
        '/': (200, HTML, b'<!DOCTYPE html><title>mochitest index /</title><p>index'),
        f'{head.DIR}file_dummy.html': (200, HTML, head.FILE_DUMMY_HTML),
        f'{head.DIR}file_title.html': (200, HTML, b'''<html>
<head>
<title>Different title test page</title>
<meta http-equiv="Content-Type" content="text/html;charset=utf-8"></meta>
</head>
<body>
<p>A page with a different title</p>
</body>
</html>
'''),
    }

    def window_titles(self):
        """The titles of the browser's windows."""
        return subprocess.run(
            ['xdotool', 'search', '--onlyvisible', '--maxdepth', '1', '--name', '.',
             'getwindowname', '%@'],
            env=self.browser.env(), capture_output=True, text=True, check=False).stdout.splitlines()

    def verify_title(self, start, text):
        """verifyTitle(): a window has a title that starts with `start` and
        includes `text`, once the browser has set it. The test has one window
        at its pages at a time."""
        wait_for(lambda: any(title.startswith(start) and text in title
                             for title in self.window_titles()),
                 what=f'a window title that starts with {start!r} and includes {text!r}')

    def test_01_testWindowGetAll(self):
        second_win = head.open_new_browser_window(self)

        extension = self.load_extension(
            background=JS('''async function () {
      let wins = await browser.windows.getAll();
      browser.test.assertEq(2, wins.length, "Expect two windows");
      browser.test.assertEq(
        false,
        wins[0].alwaysOnTop,
        "Expect first window not to be always on top"
      );
      browser.test.assertEq(
        false,
        wins[1].alwaysOnTop,
        "Expect second window not to be always on top"
      );

      let win = await browser.windows.create({
        url: "http://example.com",
        type: "popup",
      });

      wins = await browser.windows.getAll();
      browser.test.assertEq(3, wins.length, "Expect three windows");

      wins = await browser.windows.getAll({ windowTypes: ["popup"] });
      browser.test.assertEq(1, wins.length, "Expect one window");
      browser.test.assertEq("popup", wins[0].type, "Expect type to be popup");

      wins = await browser.windows.getAll({ windowTypes: ["normal"] });
      browser.test.assertEq(2, wins.length, "Expect two windows");
      browser.test.assertEq("normal", wins[0].type, "Expect type to be normal");
      browser.test.assertEq("normal", wins[1].type, "Expect type to be normal");

      wins = await browser.windows.getAll({ windowTypes: ["popup", "normal"] });
      browser.test.assertEq(3, wins.length, "Expect three windows");

      await browser.windows.remove(win.id);

      browser.test.notifyPass("getAll");
    }'''))

        extension.startup()
        extension.await_finish('getAll')
        extension.unload()

        head.close_window(self, second_win)

    def create_api_win(self, extension, options):
        """createApiWin(): the add-on opens a window at START_URL; its ID,
        and the page in it."""
        extension.send_message('create', options)
        api_win = extension.await_message('created')
        page = self.browser.page(START_URL)
        page.wait_loaded(START_URL)
        # Created window starts with the expected preface and includes the
        # right title text.
        self.verify_title(options.get('titlePreface') or START_TITLE, START_TITLE)
        return api_win['id'], page

    def update_window(self, extension, options, api_win, expected):
        extension.send_message('update', options, api_win, expected)
        extension.await_message('updated')
        after = expected['after']
        # Updated window starts with the expected preface and includes the
        # right title text.
        self.verify_title(after['preface'] or after['text'], after['text'])
        # The add-on's window IDs are DevTools' too.
        head.close_window(self, api_win)

    def test_02_testWindowTitle(self):
        extension = self.load_extension(
            background=JS('''async function background() {
    browser.test.onMessage.addListener(
      async (msg, options, windowId, expected) => {
        if (msg === "create") {
          let win = await browser.windows.create(options);
          browser.test.sendMessage("created", win);
        }
        if (msg === "update") {
          let win = await browser.windows.get(windowId);
          browser.test.assertTrue(
            win.title.startsWith(expected.before.preface),
            "Window has the expected title preface before update."
          );
          browser.test.assertTrue(
            win.title.includes(expected.before.text),
            "Window has the expected title text before update."
          );
          win = await browser.windows.update(windowId, options);
          browser.test.assertTrue(
            win.title.startsWith(expected.after.preface),
            "Window has the expected title preface after update."
          );
          browser.test.assertTrue(
            win.title.includes(expected.after.text),
            "Window has the expected title text after update."
          );
          browser.test.sendMessage("updated", win);
        }
      }
    );
  }'''),
            manifest={
                'permissions': ['tabs'],
            })

        extension.startup()

        # Create a window without a preface.
        api_win, _ = self.create_api_win(extension, {'url': START_URL})

        # Add a titlePreface to the window.
        self.update_window(extension, {'titlePreface': PREFACE1}, api_win, {
            'before': {'preface': '', 'text': START_TITLE},
            'after': {'preface': PREFACE1, 'text': START_TITLE},
        })

        # Create a window with a preface.
        api_win, page = self.create_api_win(extension, {'url': START_URL, 'titlePreface': PREFACE1})

        # Navigate to a different url and check that title is reflected.
        self.load_url(page, NEW_URL)
        self.verify_title(PREFACE1, NEW_TITLE)

        # Update the titlePreface of the window.
        self.update_window(extension, {'titlePreface': PREFACE2}, api_win, {
            'before': {'preface': PREFACE1, 'text': NEW_TITLE},
            'after': {'preface': PREFACE2, 'text': NEW_TITLE},
        })

        # Create a window with a preface.
        api_win, _ = self.create_api_win(extension, {'url': START_URL, 'titlePreface': PREFACE1})

        # Update the titlePreface of the window with an empty string.
        self.update_window(extension, {'titlePreface': ''}, api_win, {
            'before': {'preface': PREFACE1, 'text': START_TITLE},
            'after': {'preface': '', 'text': START_TITLE},
        })

        # Create a window with a preface.
        api_win, _ = self.create_api_win(extension, {'url': START_URL, 'titlePreface': PREFACE1})

        # Update the window without a titlePreface.
        self.update_window(extension, {}, api_win, {
            'before': {'preface': PREFACE1, 'text': START_TITLE},
            'after': {'preface': PREFACE1, 'text': START_TITLE},
        })

        extension.unload()

    # Test that the window title is only available with the correct tab
    # permissions.
    def test_03_testWindowTitlePermissions(self):
        tab = self.open_tab('http://example.com/')

        extension = self.load_extension(
            background=JS('''async function background() {
      function awaitMessage(name) {
        return new Promise(resolve => {
          browser.test.onMessage.addListener(function listener(...msg) {
            if (msg[0] === name) {
              browser.test.onMessage.removeListener(listener);
              resolve(msg[1]);
            }
          });
        });
      }

      let window = await browser.windows.getCurrent();

      browser.test.assertEq(
        undefined,
        window.title,
        "Window title should be null without tab permission"
      );

      browser.test.sendMessage("grant-activeTab");
      let expectedTitle = await awaitMessage("title");

      window = await browser.windows.getCurrent();
      browser.test.assertEq(
        expectedTitle,
        window.title,
        "Window should have the expected title with tab permission granted"
      );

      await browser.test.notifyPass("window-title-permissions");
    }'''),
            manifest={
                'permissions': ['activeTab'],
                'browser_action': {
                    'default_area': 'navbar',
                },
            })

        extension.startup()

        extension.await_message('grant-activeTab')
        self.browser.click_view(self.browser.toolbar_button(extension.id))
        title = wait_for(lambda: next((title for title in self.window_titles()
                                       if title.startswith('mochitest index /')), None),
                         what="the window's title")
        extension.send_message('title', title)

        extension.await_finish('window-title-permissions')

        extension.unload()

        self.browser.close_target(tab)

    def test_04_testWindowOpenPopupType(self):
        extension = self.load_extension(
            background=JS('''async function background() {
      let windowCreated = new Promise(resolve => {
        browser.windows.onCreated.addListener(function listener(win) {
          browser.windows.onCreated.removeListener(listener);
          resolve(win.id);
        });
      });

      browser.test.sendMessage("ready");
      let popupWindowId = await windowCreated;
      let popupWindow = await browser.windows.get(popupWindowId);

      browser.test.assertEq(
        "popup",
        popupWindow.type,
        "window.open popup should have type 'popup'"
      );

      let popupWindows = await browser.windows.getAll({
        windowTypes: ["popup"],
      });
      browser.test.assertTrue(
        popupWindows.some(w => w.id === popupWindowId),
        "window.open popup should appear in popup windowTypes filter"
      );

      await browser.windows.remove(popupWindowId);
      browser.test.notifyPass("window-open-popup-type");
    }'''))

        extension.startup()
        extension.await_message('ready')

        # The page that opens the popup: the test's own tab, with a click's
        # user activation, which the popup blocker asks for.
        tab = self.open_tab('http://example.com/')
        tab.eval("void window.open('http://example.com', '_blank', 'popup')")

        extension.await_finish('window-open-popup-type')
        extension.unload()

        self.browser.close_target(tab)

    def test_05_testInvalidWindowId(self):
        extension = self.load_extension(
            background=JS('''async function background() {
      await browser.test.assertRejects(
        // Assuming that this windowId does not exist.
        browser.windows.get(123456789),
        /Invalid window/,
        "Should receive invalid window"
      );
      browser.test.notifyPass("windows.get.invalid");
    }'''))

        extension.startup()
        extension.await_finish('windows.get.invalid')
        extension.unload()
