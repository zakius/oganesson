"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_eventpage_settings.js.

The add-ons' code is Firefox's, as it is. Firefox turns on its pref
extensions.eventPages.enabled; this browser runs event pages without it.
terminateBackground() is the event page stopping when idle, quick with
EVENT_PAGE_ARGS. Firefox's restart of the add-on manager is a restart of the
browser (restart_browser()), with both add-ons loaded with
use_addon_manager='permanent'. After the restart, Firefox's event page waits
for an event; this browser starts it as it loads the add-on, so the port waits
for it to stop again before the change that must wake it.

The test's own changes take this browser's form. Firefox's home page, the
pref browser.startup.homepage, is the profile's `homepage`, which the user
sets in Settings (settingsPrivate), with `homepage_is_newtabpage` off (the
class's prefs). Firefox's AboutNewTab.newTabURL, which an add-on's
chrome_url_overrides sets in Firefox, is an add-on that overrides the new tab
page here.

Left out: AddonTestUtils' start of Gecko's add-on manager; the setup task's
prefs browser.cache.disk.enable and browser.cache.memory.enable, Gecko prefs
that this browser has no setting for; terminateBackground()'s
disableResetIdleForTest, a test-only hook of Gecko's idle timer;
assertPersistentListeners(), which reads Gecko's primed listeners; and the
browser-delayed-startup-finished notification, a Gecko internal."""

from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest
from firefox import head_containers


class EventPageSettingsTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)
    prefs = {'homepage_is_newtabpage': False}

    def test_01_setup(self):
        # Firefox's task starts Gecko's add-on manager and sets the cache
        # prefs, which the port leaves out (the docstring says why).
        pass

    # Other tests exist for all the settings, this smoke tests that the
    # settings will startup an event page.
    def test_02_browser_settings(self):
        set_ext = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'permissions': ['browserSettings', 'privacy'],
            },
            background=JS('''function background() {
      browser.test.onMessage.addListener(async (msg, apiName, value) => {
        let apiObj = apiName.split(".").reduce((o, i) => o[i], browser);
        let result = await apiObj.set({ value });
        if (msg === "set") {
          browser.test.assertTrue(result, "set returns true.");
        } else {
          browser.test.assertFalse(result, "set returns false for a no-op.");
        }
      });
    }'''))
        set_ext.startup()

        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'permissions': ['browserSettings', 'privacy'],
                'background': {'persistent': False},
            },
            background=JS('''function background() {
      browser.browserSettings.cacheEnabled.onChange.addListener(() => {
        browser.test.log("cacheEnabled received");
        browser.test.sendMessage("cacheEnabled");
      });
      browser.browserSettings.homepageOverride.onChange.addListener(() => {
        browser.test.sendMessage("homepageOverride");
      });
      browser.browserSettings.newTabPageOverride.onChange.addListener(() => {
        browser.test.sendMessage("newTabPageOverride");
      });
      browser.privacy.services.passwordSavingEnabled.onChange.addListener(
        () => {
          browser.test.sendMessage("passwordSavingEnabled");
        }
      );
    }'''))
        extension.startup()

        extension.terminate_background()

        # testing cacheEnabled
        set_ext.send_message('set', 'browserSettings.cacheEnabled', False)
        extension.await_message('cacheEnabled')

        extension.terminate_background()

        # testing homepageOverride
        head_containers.set_pref(self, 'homepage', 'http://homepage.example.com')
        extension.await_message('homepageOverride')

        # Firefox's branch for a browser that isn't Android or Thunderbird.
        extension.terminate_background()

        # testing newTabPageOverride
        new_tab = self.load_extension(
            manifest={'chrome_url_overrides': {'newtab': 'newtab.html'}},
            files={'newtab.html': '<!DOCTYPE html><meta charset="utf-8">'})
        new_tab.startup()
        extension.await_message('newTabPageOverride')

        extension.terminate_background()

        # testing passwordSavingEnabled
        set_ext.send_message('set', 'privacy.services.passwordSavingEnabled', True)
        extension.await_message('passwordSavingEnabled')

        # The new tab page's add-on is temporary, and goes with the restart.
        self.restart_browser()
        extension.terminate_background()

        # testing homepageOverride after AOM restart
        head_containers.set_pref(self, 'homepage', 'http://test.example.com')
        extension.await_message('homepageOverride')

        extension.unload()
        set_ext.unload()
