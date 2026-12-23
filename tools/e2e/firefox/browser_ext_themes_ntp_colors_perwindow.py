"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_ntp_colors_perwindow.js.

Firefox reads the colours from about:newtab and about:home in each window; the
port reads the new tab page's in each window, and opens the second window
itself. Chromium's new tab page has no lwt-newtab attributes."""

from extension_test_utils import JS, FirefoxTest
from firefox import head
from harness import wait_for

NTP_COLORS = ('new-tab-page-background', 'new-tab-page-most-visited-tile-background',
              'new-tab-page-text')


def theme_colors(theme):
    colors = theme['colors']
    return [colors['ntp_background'], colors['ntp_card_background'], colors['ntp_text']]


class ThemesNtpColorsPerWindowTest(FirefoxTest):
    def test_01_per_window_ntp_theme(self):
        first = head.colors_page(self.browser)
        default = head.window_colors(first, *NTP_COLORS)
        extension = self.load_extension(
            manifest={
                'permissions': ['theme'],
            },
            background=JS('''async function() {
              function promiseMessage(message) {
                return new Promise(resolve => {
                  let listener = msg => {
                    if (msg == message) {
                      browser.test.onMessage.removeListener(listener);
                      resolve();
                    }
                  };
                  browser.test.onMessage.addListener(listener);
                });
              }

              function removeWindow(winId) {
                return new Promise(resolve => {
                  let listener = removedWinId => {
                    if (removedWinId == winId) {
                      browser.windows.onRemoved.removeListener(listener);
                      resolve();
                    }
                  };
                  browser.windows.onRemoved.addListener(listener);
                  browser.windows.remove(winId);
                });
              }

              async function checkWindow(theme, name) {
                let windowChecked = promiseMessage("checked-window");
                browser.test.sendMessage("check-window", { theme, name });
                await windowChecked;
              }

              const darkTextTheme = {
                colors: {
                  frame: "#add8e6",
                  tab_background_text: "#000",
                  ntp_background: "#add8e6",
                  ntp_card_background: "#ff0000",
                  ntp_text: "#000000",
                },
              };

              const brightTextTheme = {
                colors: {
                  frame: "#00008b",
                  tab_background_text: "#add8e6",
                  ntp_background: "#00008b",
                  ntp_card_background: "#00ff00",
                  ntp_text: "#add8e6",
                },
              };

              let [{ id: winId }] = await browser.windows.getAll();
              let windowOpened = promiseMessage("opened-window");
              browser.test.sendMessage("open-window");
              await windowOpened;
              let { id: secondWinId } = (await browser.windows.getAll()).find(
                win => win.id != winId
              );

              browser.test.log("Test that single window update works");
              await browser.theme.update(winId, darkTextTheme);
              await checkWindow(darkTextTheme, "first");
              await checkWindow(null, "second");

              browser.test.log("Test that applying different themes on both windows");
              await browser.theme.update(secondWinId, brightTextTheme);
              await checkWindow(darkTextTheme, "first");
              await checkWindow(brightTextTheme, "second");

              browser.test.log("Test resetting the theme on one window");
              await browser.theme.reset(winId);
              await checkWindow(null, "first");
              await checkWindow(brightTextTheme, "second");

              await removeWindow(secondWinId);
              await checkWindow(null, "first");
              browser.test.notifyPass("perwindow-ntp-theme");
            }'''))

        extension.startup()
        extension.await_message('open-window')
        pages = {'first': first, 'second': head.colors_page(self.browser, new_window=True)}
        extension.send_message('opened-window')
        for _ in range(7):
            check = extension.await_message('check-window')
            expected = theme_colors(check['theme']) if check['theme'] else default
            wait_for(lambda: head.window_colors(pages[check['name']], *NTP_COLORS) == expected,
                     what=f"{expected} in the {check['name']} window")
            extension.send_message('checked-window')
        extension.await_finish('perwindow-ntp-theme')
        extension.unload()
