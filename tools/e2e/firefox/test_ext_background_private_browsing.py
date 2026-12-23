"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_background_private_browsing.js.

The add-on's code is Firefox's, as it is. Firefox's permanent private
browsing (the pref browser.privatebrowsing.autostart) is here the policy that
forces private windows: the pref incognito.mode_availability, at 2.
"""

from extension_test_utils import JS, FirefoxTest

# policy::IncognitoModeAvailability::kForced.
FORCED = 2


class BackgroundPrivateBrowsingTest(FirefoxTest):
    prefs = {'incognito': {'mode_availability': FORCED}}

    def test_01_background_incognito(self):
        extension = self.load_extension(
            incognito_override='spanning',
            background=JS('''async function background() {
      browser.test.assertEq(
        window,
        browser.extension.getBackgroundPage(),
        "Caller should be able to access itself as a background page"
      );
      browser.test.assertEq(
        window,
        await browser.runtime.getBackgroundPage(),
        "Caller should be able to access itself as a background page"
      );

      browser.test.assertEq(
        browser.extension.inIncognitoContext,
        true,
        "inIncognitoContext is true for permanent private browsing"
      );

      browser.test.notifyPass("incognito");
    }'''))

        extension.startup()

        extension.await_finish('incognito')

        extension.unload()
