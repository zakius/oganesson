"""Port of Firefox's
browser/components/extensions/test/xpcshell/test_ext_chrome_settings_overrides_home.js.

Only test_overriding_homepage_locale: the other tasks are about the list of home
pages that Mozilla's Remote Settings tell Firefox to ignore, and this browser asks
no server for one.

The home page is what browserSettings.homepageOverride gives, in an add-on of the
test's own. The browser restarts in Spanish with --lang=es, so the add-on's Spanish
folder is es, not es_ES: Chromium reads a region's messages only in its own
region."""

from extension_test_utils import JS, FirefoxTest


class ChromeSettingsOverridesHomeLocaleTest(FirefoxTest):

    def home_page(self):
        """HomePage.get()"""
        reader = self.load_extension(
            manifest={'permissions': ['browserSettings']},
            background=JS('''async function background() {
                let homepage = await browser.browserSettings.homepageOverride.get({});
                browser.test.sendMessage("homepage", homepage.value);
              }'''))
        reader.startup()
        value = reader.await_message('homepage')
        reader.unload()
        return value

    def test_03_overriding_homepage_locale(self):
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'homepage@example.com'}},
                'chrome_settings_overrides': {'homepage': '/__MSG_homepage__'},
                'name': 'extension',
                'default_locale': 'en',
            },
            use_addon_manager='permanent',
            files={
                '_locales/en/messages.json': {
                    'homepage': {'message': 'homepage.html', 'description': 'homepage'},
                },
                '_locales/es/messages.json': {
                    'homepage': {'message': 'default.html', 'description': 'homepage'},
                },
            })
        extension.startup()
        self.is_(self.home_page(), f'chrome-extension://{extension.id}/homepage.html',
                 'Should have overridden the new homepage')

        # Set the new locale now.
        self.browser.args = [arg for arg in self.browser.args if not arg.startswith('--lang=')]
        self.browser.args.append('--lang=es')
        self.restart_browser()
        self.is_(self.home_page(), f'chrome-extension://{extension.id}/default.html',
                 'Should have overridden the new homepage')

        # The test's end closes the browser, whose dialogs are in Spanish now.
        self.permanent.remove(extension.folder)
        self.extensions.remove(extension)
