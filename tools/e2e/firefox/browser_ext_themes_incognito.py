"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_incognito.js."""

import json

from extension_test_utils import JS, FirefoxTest


class ThemesIncognitoTest(FirefoxTest):
    def test_01_theme_incognito_not_allowed(self):
        window_extension = self.load_extension(
            incognito_override='spanning',
            background=JS('''async function background() {
              const theme = {
                colors: {
                  frame: "black",
                  tab_background_text: "black",
                },
              };
              let window = await browser.windows.create({ incognito: true });
              browser.test.onMessage.addListener(async message => {
                if (message == "update") {
                  browser.theme.update(window.id, theme);
                  return;
                }
                await browser.windows.remove(window.id);
                browser.test.sendMessage("done");
              });
              browser.test.sendMessage("ready", window.id);
            }'''),
            manifest={
                'permissions': ['theme'],
            })
        window_extension.startup()
        w_id = window_extension.await_message('ready')

        extension = self.load_extension(
            background=JS('''async function background(windowId) {
              const theme = {
                colors: {
                  frame: "black",
                  tab_background_text: "black",
                },
              };

              browser.theme.onUpdated.addListener(() => {
                browser.test.log("got theme onChanged");
                browser.test.fail("theme");
              });
              await browser.test.assertRejects(
                browser.theme.getCurrent(windowId),
                /Invalid window ID/,
                "API should reject getting window theme"
              );
              await browser.test.assertRejects(
                browser.theme.update(windowId, theme),
                /Invalid window ID/,
                "API should reject updating theme"
              );
              await browser.test.assertRejects(
                browser.theme.reset(windowId),
                /Invalid window ID/,
                "API should reject reseting theme on window"
              );

              browser.test.sendMessage("start");
            }''', json.dumps(w_id)),
            manifest={
                'permissions': ['theme'],
            })

        extension.startup()
        extension.await_message('start')
        window_extension.send_message('update')

        window_extension.send_message('close')
        window_extension.await_message('done')
        window_extension.unload()
        extension.unload()
