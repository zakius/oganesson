"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_incognito.js.

Firefox reads privateBrowsingAllowed from its own objects; the port asks the
add-on, with extension.isAllowedIncognitoAccess(). It leaves out the two tests
of privileged add-ons, which this browser doesn't have."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS('''async function() {
  browser.test.sendMessage(
    "allowed",
    await browser.extension.isAllowedIncognitoAccess()
  );
}''')


class IncognitoTest(FirefoxTest):
    def run_incognito_test(self, private_browsing_allowed, **extension_data):
        extension = self.load_extension(background=BACKGROUND, **extension_data)
        extension.startup()
        self.assertEqual(extension.await_message('allowed'), private_browsing_allowed,
                         'privateBrowsingAllowed in extension')
        return extension

    def test_01_extension_incognito_spanning(self):
        self.run_incognito_test(False).unload()

    def test_02_extension_incognito_override_spanning(self):
        self.run_incognito_test(True, incognito_override='spanning').unload()

    def test_05_extension_upgrade_not_allowed(self):
        def manifest(version, incognito):
            return {
                'version': version,
                'browser_specific_settings': {'gecko': {'id': 'upgrade@mochi.test'}},
                'incognito': incognito,
            }

        self.run_incognito_test(
            True, manifest=manifest('1.0', 'spanning'), incognito_override='spanning')

        upgraded = self.run_incognito_test(False, manifest=manifest('2.0', 'not_allowed'))
        self.assertEqual(self.browser.extension_info(upgraded.id)['version'], '2.0',
                         'Expected extension version')
        upgraded.unload()
