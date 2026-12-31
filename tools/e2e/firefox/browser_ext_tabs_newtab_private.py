"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_newtab_private.js.

Use actual new tabs for AboutNewTab.newTabURL and BROWSER_NEW_TAB_URL,
and the private-window switch in chrome://extensions for Firefox's internal
permission. Left out the two Gecko prefs that mirror these settings."""

from extension_test_utils import FirefoxTest
from firefox import head, head_page_overrides

NEWTAB = 'webext-newtab-1.html'


class TabsNewTabPrivateTest(FirefoxTest):

    def test_new_tab_private(self):
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': '@private-newtab'}},
                'chrome_url_overrides': {'newtab': NEWTAB},
            },
            files={NEWTAB: '<!DOCTYPE html><meta charset="utf-8"><body></body>'},
            use_addon_manager='permanent')
        extension.startup()
        expected = f'moz-extension://{extension.id}/{NEWTAB}'
        for allowed in (False, True):
            if allowed:
                extension.allow_in_incognito(extension.folder)
            tab = head_page_overrides.promise_new_tab(self)
            self.assertEqual(head_page_overrides.location(tab), expected)
            if not allowed:
                head_page_overrides.answer(self, head_page_overrides.KEEP_NEW_TAB)
            self.browser.close_target(tab)
            private = head.open_private_window(self)
            try:
                url = head_page_overrides.location(private)
                if allowed:
                    self.assertEqual(url, expected, 'Private window should use the override')
                else:
                    self.assertTrue(url.startswith('chrome://newtab'), url)
            finally:
                head.close_window(self, head.window_of(self, private))
        extension.unload()
