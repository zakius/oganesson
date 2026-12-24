"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_privacy_update.js.

Gecko's network prediction prefs take this browser's form (head_privacy.py):
network.prefetch-next, network.dns.disablePrefetch and
network.http.speculative-parallel-limit read Chromium's
net.network_prediction_options. The class's `prefs` set the test's first
values: network prediction on. Chromium has no number of speculative
connections, so Firefox's first value of network.http.speculative-parallel-limit,
10, is its default here: on reads as Firefox's default, 6.
The bundled uBlock Origin's "Disable pre-fetching" is turned off first, so
that it no longer controls the setting, as Firefox's test profile has no
other add-on.

The add-on installs from a signed .xpi, and its server and its update are https
and signed (head_updates.py), as this browser wants of every update. The user
checks for updates on chrome://extensions, where Firefox's test asks Gecko's
add-on manager (promiseFindAddonUpdates(), promiseCompleteAllInstalls()), and
extension.version is the version that page gives. The 2.0 .xpi has the test's
own add-on token in it, so that its reports count.

Left out: AddonTestUtils' start and stop of Gecko's add-on manager, its
overrideCertDB(), and extensions.checkUpdateSecurity, a Gecko pref that lets
an update come over HTTP: this browser has no such pref. The add-ons' code
is Firefox's, as it is."""

import json

from extension_test_utils import JS, TEST_API, TEST_API_FILE, generate_files
from firefox import head_privacy
from firefox.head_updates import UpdateTest

EXTENSION_ID = 'test_privacy_addon_update@tests.mozilla.org'

# Create a object to hold the values to which we will initialize the prefs.
PREFS = {
    'network.prefetch-next': True,
    'network.http.speculative-parallel-limit': head_privacy.SPECULATIVE_PARALLEL_LIMIT,
    'network.dns.disablePrefetch': False,
}

BACKGROUND = JS('''async function background() {
    browser.test.onMessage.addListener(async (msg, data) => {
      let settingData;
      switch (msg) {
        case "get":
          settingData =
            await browser.privacy.network.networkPredictionEnabled.get({});
          browser.test.sendMessage("privacyData", settingData);
          break;

        case "set":
          await browser.privacy.network.networkPredictionEnabled.set(data);
          settingData =
            await browser.privacy.network.networkPredictionEnabled.get({});
          browser.test.sendMessage("privacyData", settingData);
          break;
      }
    });
  }''')


class PrivacyUpdateTest(UpdateTest):
    # PREFS, in this browser's form.
    prefs = {
        'net': {'network_prediction_options': head_privacy.PREDICTION_STANDARD},
    }

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        head_privacy.release_ubo_settings(cls.browser)

    def test_01_privacy_update(self):
        extension = self.load_extension(
            manifest={
                'version': '1.0',
                'browser_specific_settings': {
                    'gecko': {
                        'id': EXTENSION_ID,
                        'update_url': 'https://example.com/test_update.json',
                    },
                },
                'permissions': ['privacy'],
            },
            background=BACKGROUND)

        # createTempWebExtensionFile(), and the server's registerFile().
        files = generate_files({
            'version': '2.0',
            'browser_specific_settings': {
                'gecko': {
                    'id': EXTENSION_ID,
                },
            },
            'permissions': ['privacy'],
        }, BACKGROUND, None)
        files[TEST_API_FILE] = TEST_API.replace('%TOKEN%', extension.token)
        self.serve_xpi('/addons/test_privacy-2.0.xpi', files)
        self.updates.routes['/test_update.json'] = (
            200, {'Content-Type': 'application/json'}, json.dumps({
                'addons': {
                    EXTENSION_ID: {
                        'updates': [
                            {
                                'version': '2.0',
                                'update_link': 'https://example.com/addons/test_privacy-2.0.xpi',
                            },
                        ],
                    },
                },
            }).encode())

        self.install(extension)

        # Change the value to false.
        extension.send_message('set', {'value': False})
        data = extension.await_message('privacyData')
        self.check(not data['value'], 'get returns expected value after setting.')

        self.is_(self.version(extension), '1.0',
                 'The installed addon has the expected version.')

        extension.ready = False
        self.check_for_updates(extension)
        # extension.awaitStartup()
        self.wait_reports(lambda: extension.ready, 'the update to start')

        self.is_(self.version(extension), '2.0',
                 'The updated addon has the expected version.')

        extension.send_message('get')
        data = extension.await_message('privacyData')
        self.check(not data['value'], 'get returns expected value after updating.')

        # Verify the prefs are still set to match the "false" setting.
        for pref in PREFS:
            msg = f'{pref} set correctly.'
            if pref == 'network.http.speculative-parallel-limit':
                expected_value = 0
            else:
                expected_value = not PREFS[pref]
            self.is_(head_privacy.preference(self, pref), expected_value, msg)

        extension.unload()
