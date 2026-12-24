"""Port of Firefox's
browser/components/extensions/test/xpcshell/test_ext_homepage_overrides_private.js.

Firefox's test runs with every window private. Here a private window beside the
regular ones opens its home page with the Home button. The add-on's home page is a
web page: Chromium opens a page of an add-on in a private tab only for one in
split mode. The user lets the add-on into private windows in chrome://extensions,
Firefox's internal:privateBrowsingAllowed. Left out: AddonTestUtils' start and stop
of Gecko's add-on manager, and Gecko's prefs of the home page."""

import json

from extension_test_utils import FirefoxTest
from firefox import head, head_page_overrides
from harness import wait_for

EXTENSION_ID = 'test_overrides@tests.mozilla.org'
HOMEPAGE_URI = 'webext-homepage-1.html'


class HomepageOverridesPrivateTest(FirefoxTest):
    prefs = {'homepage_is_newtabpage': True, 'browser': {'show_home_button': True}}
    hosts = ('example.com',)
    routes = {f'/{HOMEPAGE_URI}': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html>home')}

    def load(self, version, **manifest):
        extension = self.load_extension(manifest={
            'version': version,
            'browser_specific_settings': {'gecko': {'id': EXTENSION_ID}},
            **manifest,
        })
        extension.startup()
        return extension

    def verify_home_page(self, overridden):
        """verifyPrefSettings(): the home page of a private window."""
        page = head.open_private_window(self)
        default_homepage_url = head_page_overrides.location(page)
        self.load_url(page, 'chrome://version/')
        # Waits until the tab shows it.
        head_page_overrides.click_home(
            self, page, HOMEPAGE_URI if overridden else default_homepage_url)
        head.close_window(self, head.window_of(self, page))

    def update_private_permission(self, allowed, extension):
        """promiseUpdatePrivatePermission()"""
        page = self.open_tab('chrome://extensions')
        try:
            wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
            page.eval('chrome.developerPrivate.updateExtensionConfiguration('
                      f'{{extensionId: {json.dumps(extension.id)}, '
                      f'incognitoAccess: {json.dumps(allowed)}}})')
        finally:
            self.browser.close_target(page)
        self.verify_home_page(allowed)

    def test_01_overrides_private(self):
        extension = self.load(
            '1.0', chrome_settings_overrides={'homepage': f'http://example.com/{HOMEPAGE_URI}'})

        # The dialog about the home page opens once: the user keeps it.
        tab = self.open_tab('about:blank')
        head_page_overrides.click_home(self, tab, HOMEPAGE_URI)
        head_page_overrides.answer(self, head_page_overrides.KEEP_HOME)
        self.browser.close_target(tab)

        self.verify_home_page(False)
        # add permission to extension
        self.update_private_permission(True, extension)
        # remove permission from extension
        self.update_private_permission(False, extension)
        # set back to true to test upgrade removing extension control
        self.update_private_permission(True, extension)

        upgraded = self.load('2.0')
        self.verify_home_page(False)
        upgraded.unload()
        extension.unload()
