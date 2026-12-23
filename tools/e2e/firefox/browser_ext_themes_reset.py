"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_reset.js.

In Firefox, theme.update() replaces the user's static theme for good, and
reset() then leaves an empty theme. Here the static theme is the user's own,
which reset() brings back: the last check of
test_01_theme_reset_global_static_theme expects that."""

from extension_test_utils import JS, FirefoxTest


class ThemesResetTest(FirefoxTest):
    def test_01_theme_reset_global_static_theme(self):
        global_theme_extension = self.load_extension(
            manifest={
                'theme': {
                    'colors': {
                        'frame': '#123456',
                        'tab_background_text': '#fedcba',
                    },
                },
            })

        extension = self.load_extension(
            manifest={
                'permissions': ['theme'],
            },
            background=JS('''async function() {
              // The browser builds a theme on another thread, so it may come
              // after the add-on starts.
              while (
                (await browser.theme.getCurrent()).colors.frame !== "#123456"
              ) {
                await new Promise(resolve => setTimeout(resolve, 50));
              }

              await browser.theme.reset();
              let theme_after_reset = await browser.theme.getCurrent();

              browser.test.assertEq(
                "#123456",
                theme_after_reset.colors.frame,
                "Theme from other extension should not be cleared upon reset()"
              );

              let theme = {
                colors: {
                  frame: "#CF723F",
                },
              };

              await browser.theme.update(theme);
              await browser.theme.reset();
              let final_reset_theme = await browser.theme.getCurrent();

              browser.test.assertEq(
                JSON.stringify(theme_after_reset),
                JSON.stringify(final_reset_theme),
                "Should reset when extension had replaced the global theme"
              );
              browser.test.sendMessage("done");
            }'''))
        global_theme_extension.startup()
        extension.startup()
        extension.await_message('done')

        global_theme_extension.unload()
        extension.unload()

    def test_02_theme_reset_by_window_id(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['theme'],
            },
            background=JS('''async function() {
              let theme = {
                colors: {
                  frame: "#CF723F",
                },
              };

              let { id: winId } = await browser.windows.getCurrent();
              await browser.theme.update(winId, theme);
              let update_theme = await browser.theme.getCurrent(winId);

              browser.test.onMessage.addListener(async () => {
                let current_theme = await browser.theme.getCurrent(winId);
                browser.test.assertEq(
                  update_theme.colors.frame,
                  current_theme.colors.frame,
                  "Should not be reset by a reset(windowId) call from another extension"
                );

                browser.test.sendMessage("done");
              });

              browser.test.sendMessage("ready", winId);
            }'''))

        another_extension = self.load_extension(
            manifest={
                'permissions': ['theme'],
            },
            background=JS('''function() {
              browser.test.onMessage.addListener(async winId => {
                await browser.theme.reset(winId);
                browser.test.sendMessage("done");
              });
            }'''))

        extension.startup()
        win_id = extension.await_message('ready')

        another_extension.startup()

        # theme.reset should be ignored if the theme was set by another extension.
        another_extension.send_message(win_id)
        another_extension.await_message('done')

        extension.send_message()
        extension.await_message('done')

        another_extension.unload()
        extension.unload()
