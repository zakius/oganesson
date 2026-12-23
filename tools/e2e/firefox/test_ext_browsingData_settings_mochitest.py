"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_browsingData_settings.html.

The add-on's code is Firefox's, as it is. Firefox's dialog has all five data
types ticked in a new profile. This browser's has them all but form data, so
the test's profile has that one ticked too. browsingData.settings() gives what
is ticked, in both browsers."""

from extension_test_utils import JS, FirefoxTest

SETTINGS_LIST = sorted(['cache', 'cookies', 'history', 'formData', 'downloads'])

BACKGROUND = JS(r'''async function background() {
    browser.browsingData.settings().then(settings => {
      browser.test.sendMessage("settings", settings);
    });
  }''')


class BrowsingDataSettingsTest(FirefoxTest):
    prefs = {'browser': {'clear_data': {'form_data': True}}}

    def test_01_settings(self):
        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'permissions': ['browsingData'],
            })

        extension.startup()
        settings = extension.await_message('settings')

        # Verify that we get the keys back we expect.
        for name in ('dataToRemove', 'dataRemovalPermitted'):
            self.is_(sorted(key for key, value in settings[name].items() if value),
                     SETTINGS_LIST, f'{name} contains expected properties.')
        self.is_('since' in settings['options'], True, 'options contains |since|')

        extension.unload()
