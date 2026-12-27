"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_themes_warnings.js.

Firefox's warnings are in its browser console. Here theme.update()'s are in the
console of the page that called it, and those of an unpacked theme in the
browser's log; the harness finds both in the log. Left out: theme_experiment,
which only Mozilla's own add-ons use."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_themes import load_theme, wait_logged


class ThemesWarningsTest(FirefoxTest):
    def test_01_static_theme(self):
        for name in ('colors', 'images', 'properties'):
            with self.subTest(name):
                offset = self.browser.log_path.stat().st_size
                extension = load_theme(self, {name: {'such_property': 'much_wow'}})
                wait_logged(self.browser, offset,
                            f'Unrecognized theme property found: {name}.such_property')
                extension.unload()

    def test_02_dynamic_theme(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['theme'],
            },
            background=JS('''function() {
              browser.test.onMessage.addListener((msg, details) => {
                if (msg === "update-theme") {
                  browser.theme.update(details).then(() => {
                    browser.test.sendMessage("theme-updated");
                  });
                } else {
                  browser.theme.reset().then(() => {
                    browser.test.sendMessage("theme-reset");
                  });
                }
              });
            }'''))

        extension.startup()

        for name in ('colors', 'images', 'properties'):
            offset = self.browser.log_path.stat().st_size
            extension.send_message('update-theme', {name: {'such_property': 'much_wow'}})
            extension.await_message('theme-updated')
            wait_logged(self.browser, offset,
                        f'Unrecognized theme property found: {name}.such_property')

        extension.unload()
