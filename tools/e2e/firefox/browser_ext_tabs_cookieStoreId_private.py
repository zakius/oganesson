"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_cookieStoreId_private.js.

The add-on's code is Firefox's, as it is, but for the container's ID:
Firefox's first container, firefox-container-1, is Personal here,
firefox-container-personal.

Firefox runs the test in permanent private browsing mode (its test
manifest's pref browser.privatebrowsing.autostart). Here that is the
policy that forces private windows: the pref incognito.mode_availability,
at 2. The test's check that the pref is set, Assert.equal() on Gecko's pref
service, is left out. Its pref privacy.userContext.enabled, which turns
Firefox's containers on, has no equal: this browser's containers are always
on."""

from extension_test_utils import JS, FirefoxTest

# policy::IncognitoModeAvailability::kForced.
FORCED = 2


class TabsCookieStoreIdPrivateTest(FirefoxTest):
    prefs = {'incognito': {'mode_availability': FORCED}}

    def test_01_perma_private_browsing_mode(self):
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={
                'permissions': ['tabs', 'cookies'],
            },
            background=JS(r'''async function background() {
      let win = await browser.windows.create({});
      browser.test.assertTrue(
        win.incognito,
        "New window should be private when perma-PBM is enabled."
      );
      await browser.test.assertRejects(
        browser.tabs.create({
          cookieStoreId: "firefox-container-personal",
          windowId: win.id,
        }),
        /Illegal to set non-private cookieStoreId in a private window/,
        "should refuse to open container tab in private browsing window"
      );
      await browser.windows.remove(win.id);

      browser.test.sendMessage("done");
    }'''))
        extension.startup()
        extension.await_message('done')
        extension.unload()
