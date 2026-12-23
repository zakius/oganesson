"""Port of Firefox's
browser/components/extensions/test/xpcshell/test_ext_browsingData_settings.js.

The add-on's code is Firefox's, as it is. Firefox's prefs behind its dialog
(privacy.cpd.* and privacy.sanitize.timeSpan) are those of this browser's
"Delete browsing data" dialog here, which the port reads and sets as Settings
does. The time spans are the ones this browser's dialog has: 15 minutes, an
hour, a day, a week and all time, where Firefox's has 5 minutes, an hour, two
hours and everything."""

import time

from extension_test_utils import JS, FirefoxTest
from firefox.head_containers import get_pref, set_pref

PREF_DOMAIN = 'browser.clear_data.'
# Each data type's pref.
PREFS = {
    'cache': 'cache',
    'cookies': 'cookies',
    'history': 'browsing_history',
    'formData': 'form_data',
    'downloads': 'download_history',
}
SETTINGS_LIST = sorted(PREFS)

BACKGROUND = JS(r'''function background() {
    browser.test.onMessage.addListener(() => {
      browser.browsingData.settings().then(settings => {
        browser.test.sendMessage("settings", settings);
      });
    });
  }''')

MINUTE = 60 * 1000
# browsing_data::TimePeriod's values, in milliseconds.
TIME_SPANS = {
    6: 15 * MINUTE,
    0: 60 * MINUTE,
    1: 24 * 60 * MINUTE,
    2: 7 * 24 * 60 * MINUTE,
    4: None,
}


class BrowsingDataSettingsTest(FirefoxTest):

    def start(self):
        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'permissions': ['browsingData'],
            })
        extension.startup()
        return extension

    def settings(self, extension):
        extension.send_message('settings')
        return extension.await_message('settings')

    def test_01_settings_properties(self):
        extension = self.start()

        settings = self.settings(extension)

        # Verify that we get the keys back we expect.
        self.is_(sorted(settings['dataToRemove']), SETTINGS_LIST,
                 'dataToRemove contains expected properties.')
        self.is_(sorted(settings['dataRemovalPermitted']), SETTINGS_LIST,
                 'dataRemovalPermitted contains expected properties.')

        for key, value in settings['dataToRemove'].items():
            self.is_(value, get_pref(self, PREF_DOMAIN + PREFS[key]),
                     f'{key} property of dataToRemove matches the expected pref.')
        for key, value in settings['dataRemovalPermitted'].items():
            self.is_(value, True, f'{key} property of dataRemovalPermitted is true.')

        # Explicitly set a pref to both true and false and then check.
        for value in (True, False):
            set_pref(self, PREF_DOMAIN + 'cache', value)
            self.is_(self.settings(extension)['dataToRemove']['cache'], value,
                     f'Preference that was set to {value} returns {value}.')
        set_pref(self, PREF_DOMAIN + 'cache', True)

        extension.unload()

    def test_02_settings_since(self):
        extension = self.start()

        for period, span in TIME_SPANS.items():
            set_pref(self, PREF_DOMAIN + 'time_period', period)

            before = int(time.time() * 1000)
            since = self.settings(extension)['options']['since']
            after = time.time() * 1000

            if span is None:
                self.is_(since, 0, 'settings.options contains the expected since value for all time.')
                continue
            # since is computed from the current time when settings() runs, so
            # it lies between the times the message was sent and the reply
            # received.
            self.check(since >= before - span,
                       f'settings.options.since is not earlier than expected for {period}.')
            self.check(since <= after - span,
                       f'settings.options.since is not later than expected for {period}.')

        extension.unload()
