"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_url_overrides_newtab.js.

Firefox's doorhanger about an add-on's new tab page is Chromium's dialog here
(head_page_overrides.py): "Keep it" is Firefox's "Keep Changes". "Change it back"
turns the add-on off, where Firefox's "Manage Settings" opens its settings, in
which the user does that. The Firefox checks of the pref newTabNotification are
that the dialog doesn't open again.

Left out: a doorhanger that closes without an answer, its place, its text and its
"Learn more" link; the address bar in dontTemporarilyShowAboutExtensionPath and
test_url_selected_after_newtab_navigates; Gecko's prefs (testNewTabPrefsReset);
and test_overriding_newtab_incognito_spanning: Chromium keeps its own new tab
page in private windows, which says what a private window is, also for an add-on
that the user allows there."""

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_page_overrides
from firefox.head_page_overrides import CHANGE_NEW_TAB_BACK, KEEP_NEW_TAB


class UrlOverridesNewtabTest(FirefoxTest):

    def new_tab_extension(self, gecko_id, page='newtab.html', **manifest):
        return self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': gecko_id}},
                'chrome_url_overrides': {'newtab': page},
                **manifest,
            },
            files={page: '<h1>New tab!</h1>'})

    def promise_new_tab(self, extension=None, page='newtab.html'):
        """promiseNewTab(): a new tab, with the page of `extension` or, without
        one, the browser's own."""
        tab = head_page_overrides.promise_new_tab(self)
        url = head_page_overrides.location(tab)
        if extension:
            self.is_(url, f'moz-extension://{extension.id}/{page}',
                     'Should open correct new tab url')
        else:
            self.check(not url.startswith(('chrome-extension://', 'moz-extension://')),
                       f'The user is now on the original New Tab URL, not {url}')
        return tab

    def test_01_new_tab_opens(self):
        extension = self.new_tab_extension('newtaburl@mochi.test')
        extension.startup()
        tab = self.promise_new_tab(extension)
        head_page_overrides.answer(self, KEEP_NEW_TAB)
        self.browser.close_target(tab)
        extension.unload()

    def test_03_new_tab_keep_settings(self):
        extension = self.new_tab_extension('newtabkeep@mochi.test', version='1.0',
                                           name='New Tab Add-on')
        extension.startup()

        # Simulate opening the New Tab as a user would.
        tab = self.promise_new_tab(extension)
        # Click the Keep Changes button.
        head_page_overrides.answer(self, KEEP_NEW_TAB)

        # Close the first tab and open another new tab.
        self.browser.close_target(tab)
        tab = self.promise_new_tab(extension)
        head_page_overrides.check_no_dialog(
            self, KEEP_NEW_TAB,
            'The notification panel is not opened after keeping the changes')
        self.browser.close_target(tab)

        upgraded_extension = self.new_tab_extension('newtabkeep@mochi.test', version='2.0',
                                                    name='New Tab Add-on')
        upgraded_extension.startup()
        tab = self.promise_new_tab(upgraded_extension)
        head_page_overrides.check_no_dialog(
            self, KEEP_NEW_TAB, 'The New Tab notification is set after keeping the changes')
        self.browser.close_target(tab)
        upgraded_extension.unload()
        extension.unload()

    def test_04_new_tab_restore_settings(self):
        extension = self.new_tab_extension('newtabrestore@mochi.test', 'restore.html')
        extension.startup()
        tab = self.promise_new_tab(extension, 'restore.html')
        head_page_overrides.answer(self, CHANGE_NEW_TAB_BACK)
        head_page_overrides.close_tab(self, tab)

        # Reopen a browser tab and verify that there's no doorhanger.
        tab = self.promise_new_tab()
        head_page_overrides.check_no_dialog(
            self, KEEP_NEW_TAB, 'The notification panel is not opened after restoring')
        self.browser.close_target(tab)
        extension.unload()

    def test_05_new_tab_restore_settings_multiple(self):
        extension_one = self.new_tab_extension('newtabrestoreone@mochi.test', 'restore-one.html')
        extension_two = self.new_tab_extension('newtabrestoretwo@mochi.test', 'restore-two.html')
        extension_one.startup()
        extension_two.startup()

        tab1 = self.promise_new_tab(extension_two, 'restore-two.html')
        head_page_overrides.answer(self, CHANGE_NEW_TAB_BACK)

        # Ensure the panel opens again for the next add-on.
        tab2 = self.promise_new_tab(extension_one, 'restore-one.html')
        head_page_overrides.answer(self, CHANGE_NEW_TAB_BACK)
        head_page_overrides.close_tab(self, tab2)

        tab2 = self.promise_new_tab()
        head_page_overrides.check_no_dialog(
            self, KEEP_NEW_TAB,
            'The notification panel is closed after restoring the second time')
        head_page_overrides.close_tab(self, tab1)
        self.browser.close_target(tab2)
        extension_one.unload()
        extension_two.unload()

    def test_08_overriding_newtab_incognito_not_allowed(self):
        extension = self.new_tab_extension('newtab-private@mochi.test')
        extension.startup()
        tab = self.promise_new_tab(extension)
        head_page_overrides.answer(self, KEEP_NEW_TAB)
        self.browser.close_target(tab)

        # Verify a private window does not open the extension page.
        page = head.open_private_window(self)
        self.check(not head_page_overrides.location(page).startswith(('chrome-extension://', 'moz-extension://')),
                   'newtab not used in private window')
        head.close_window(self, head.window_of(self, page))
        extension.unload()

    def test_11_newtab_from_extension(self):
        # An add-on's new tab page opens from another add-on, whether or not it
        # is in web_accessible_resources.
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'newtab-opener@mochi.test'}},
                'chrome_url_overrides': {'newtab': 'newtab.html'},
            },
            files={
                'newtab.html': '<h1>New tab!</h1><script src="newtab.js"></script>',
                'newtab.js': JS('''() => {
                    browser.test.sendMessage("newtab-loaded");
                  }'''),
            })
        extension.startup()
        tab = self.promise_new_tab(extension)
        extension.await_message('newtab-loaded')
        head_page_overrides.answer(self, KEEP_NEW_TAB)
        self.browser.close_target(tab)

        # extension to open the newtab
        opener = self.load_extension(background=JS('''async function background() {
            let newtab = await browser.tabs.create({});
            browser.test.assertTrue(
              newtab.id !== browser.tabs.TAB_ID_NONE,
              "New tab was created."
            );
            browser.test.sendMessage("complete");
          }'''))
        opener.startup()
        opener.await_message('complete')
        extension.await_message('newtab-loaded')
        opener.unload()
        extension.unload()
