"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_chrome_settings_overrides_home.js.

The home page is what browserSettings.homepageOverride gives, in an add-on of the
test's own where Firefox's test reads the pref browser.startup.homepage. Its
default here is the new tab page, about:newtab to an add-on. The user opens the
home page with the Home button, which the class's `prefs` show.

Firefox's doorhanger about an add-on's home page is Chromium's dialog here
(head_page_overrides.py): "Restore settings" turns the add-on off, where Firefox's
"Manage Settings" opens its settings, in which the user does that.

A new window opens an add-on's home page once the user has kept it, and the new
tab page with that dialog before, where Firefox opens the home page with its
doorhanger at once. So test_07 keeps the page before it opens a window on it. An add-on sees
another add-on's page at chrome-extension://, and only its own at moz-extension://
(dubna#460).

Left out: the doorhanger's text and its "Learn more" link."""

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_containers, head_page_overrides
from firefox.head_page_overrides import KEEP_HOME, RESTORE_HOME

HOME_URI_1 = 'http://example.com/'
HOME_URI_2 = 'http://example.com/'
HOME_URI_3 = 'http://example.org/'
HOME_URI_4 = 'http://example.net/'
USER_URI = 'http://example.edu/'
DEFAULT_HOME_PAGE = 'about:newtab'

CONTROLLED_BY_THIS = 'controlled_by_this_extension'
CONTROLLED_BY_OTHER = 'controlled_by_other_extensions'
NOT_CONTROLLABLE = 'not_controllable'

BACKGROUND = JS('''function background() {
    browser.test.onMessage.addListener(async msg => {
      switch (msg) {
        case "checkHomepage": {
          let homepage = await browser.browserSettings.homepageOverride.get({});
          browser.test.sendMessage("homepage", homepage);
          break;
        }
        case "trySet": {
          let setResult = await browser.browserSettings.homepageOverride.set({
            value: "foo",
          });
          browser.test.assertFalse(
            setResult,
            "Calling homepageOverride.set returns false."
          );
          browser.test.sendMessage("homepageSet");
          break;
        }
        case "tryClear": {
          let clearResult =
            await browser.browserSettings.homepageOverride.clear({});
          browser.test.assertFalse(
            clearResult,
            "Calling homepageOverride.clear returns false."
          );
          browser.test.sendMessage("homepageCleared");
          break;
        }
      }
    });
  }''')


class ChromeSettingsOverridesHomeTest(FirefoxTest):
    prefs = {'homepage_is_newtabpage': True, 'browser': {'show_home_button': True}}

    def settings_extension(self, overrides):
        return self.load_extension(
            manifest={'chrome_settings_overrides': overrides, 'permissions': ['browserSettings']},
            background=BACKGROUND)

    def check_homepage_override(self, ext, expected_value, expected_level_of_control):
        ext.send_message('checkHomepage')
        homepage = ext.await_message('homepage')
        self.is_(homepage['value'], expected_value,
                 'homepageOverride setting returns the expected value')
        self.is_(homepage['levelOfControl'], expected_level_of_control,
                 'homepageOverride setting returns the expected levelOfControl')

    def home_page_url(self):
        """getHomePageURL()"""
        reader = self.settings_extension({})
        reader.startup()
        reader.send_message('checkHomepage')
        value = reader.await_message('homepage')['value']
        reader.unload()
        return value

    def test_01_multiple_extensions_overriding_home_page(self):
        ext1 = self.settings_extension({})
        ext2 = self.settings_extension({'homepage': HOME_URI_2})
        ext3 = self.settings_extension({'homepage': HOME_URI_3})
        ext4 = self.settings_extension({'homepage': HOME_URI_4})
        ext5 = self.settings_extension({})

        ext1.startup()
        self.check_homepage_override(ext1, DEFAULT_HOME_PAGE, NOT_CONTROLLABLE)

        ext2.startup()
        self.check_homepage_override(ext1, HOME_URI_2, CONTROLLED_BY_OTHER)

        # Verify that calling set and clear do nothing.
        ext2.send_message('trySet')
        ext2.await_message('homepageSet')
        self.check_homepage_override(ext1, HOME_URI_2, CONTROLLED_BY_OTHER)

        ext2.send_message('tryClear')
        ext2.await_message('homepageCleared')
        self.check_homepage_override(ext1, HOME_URI_2, CONTROLLED_BY_OTHER)

        ext1.unload()
        self.check_homepage_override(ext2, HOME_URI_2, CONTROLLED_BY_THIS)

        ext3.startup()
        self.check_homepage_override(ext3, HOME_URI_3, CONTROLLED_BY_THIS)

        ext2.unload()
        self.check_homepage_override(ext3, HOME_URI_3, CONTROLLED_BY_THIS)

        ext4.startup()
        self.check_homepage_override(ext3, HOME_URI_4, CONTROLLED_BY_OTHER)

        ext4.unload()
        self.check_homepage_override(ext3, HOME_URI_3, CONTROLLED_BY_THIS)

        ext3.unload()
        ext5.startup()
        self.check_homepage_override(ext5, DEFAULT_HOME_PAGE, NOT_CONTROLLABLE)
        ext5.unload()

    def test_02_extension_setting_home_page_back(self):
        head_containers.set_pref(self, 'homepage', USER_URI)
        head_containers.set_pref(self, 'homepage_is_newtabpage', False)
        try:
            self.is_(self.home_page_url(), USER_URI, 'Home url should be the user set value')

            ext1 = self.load_extension(
                manifest={'chrome_settings_overrides': {'homepage': HOME_URI_1}})
            ext1.startup()
            self.is_(self.home_page_url(), HOME_URI_1,
                     'Home url should be overridden by the second extension.')

            ext1.unload()
            self.is_(self.home_page_url(), USER_URI, 'Home url should be the user set value')
        finally:
            head_containers.set_pref(self, 'homepage_is_newtabpage', True)
        self.is_(self.home_page_url(), DEFAULT_HOME_PAGE, 'Home url should be the default')

    def test_03_disable(self):
        ext1 = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'id@tests.mozilla.org'}},
                'chrome_settings_overrides': {'homepage': HOME_URI_1},
            })
        ext1.startup()
        self.is_(self.home_page_url(), HOME_URI_1,
                 'Home url should be overridden by the extension.')

        head_page_overrides.set_enabled(self, ext1, False)
        self.is_(self.home_page_url(), DEFAULT_HOME_PAGE, 'Home url should be the default')

        head_page_overrides.set_enabled(self, ext1, True)
        self.is_(self.home_page_url(), HOME_URI_1,
                 'Home url should be overridden by the extension.')

        ext1.unload()
        self.is_(self.home_page_url(), DEFAULT_HOME_PAGE, 'Home url should be the default')

    def test_04_local(self):
        ext1 = self.load_extension(
            manifest={'chrome_settings_overrides': {'homepage': 'home.html'}})
        ext1.startup()
        self.is_(self.home_page_url(), f'chrome-extension://{ext1.id}/home.html',
                 'Home url should be relative to extension.')
        ext1.unload()

    def test_05_multiple(self):
        extension = self.load_extension(
            manifest={
                'chrome_settings_overrides': {
                    'homepage': 'https://mozilla.org/|https://developer.mozilla.org/|'
                                'https://addons.mozilla.org/',
                },
            })
        extension.startup()
        self.is_(self.home_page_url(),
                 'https://mozilla.org/%7Chttps://developer.mozilla.org/%7C'
                 'https://addons.mozilla.org/',
                 'The homepage encodes | so only one homepage is allowed')
        extension.unload()

    def home_extension(self, page, **options):
        return self.load_extension(
            manifest={'chrome_settings_overrides': {'homepage': page}},
            files={page.lstrip('/'): '<h1>home</h1>'}, **options)

    def test_06_doorhanger_homepage_button(self):
        ext1 = self.home_extension('ext1.html')
        ext2 = self.home_extension('ext2.html')
        ext1.startup()
        ext2.startup()

        tab = self.open_tab('about:blank')
        head_page_overrides.click_home(self, tab, f'{ext2.id}/ext2.html')
        head_page_overrides.answer(self, RESTORE_HOME)
        head_page_overrides.close_tab(self, tab)

        # Expect a new doorhanger for the next extension.
        tab = self.open_tab('about:blank')
        head_page_overrides.click_home(self, tab, f'{ext1.id}/ext1.html')
        # Click Keep Changes.
        head_page_overrides.answer(self, KEEP_HOME)
        self.browser.close_target(tab)

        tab = self.open_tab('about:blank')
        head_page_overrides.click_home(self, tab, f'{ext1.id}/ext1.html')
        head_page_overrides.check_no_dialog(self, KEEP_HOME, 'The confirmation is kept')
        self.browser.close_target(tab)

        ext1.unload()
        ext2.unload()
        self.is_(self.home_page_url(), DEFAULT_HOME_PAGE,
                 'The homepage is set back to default')

    def test_07_doorhanger_new_window(self):
        ext1 = self.home_extension('ext1.html')
        ext2 = self.home_extension('ext2.html')
        ext1.startup()
        ext2.startup()

        page = head.open_window(self)
        # Click Manage.
        head_page_overrides.answer(self, RESTORE_HOME)

        # Expect a new doorhanger for the next extension.
        head_page_overrides.click_home(self, page, f'{ext1.id}/ext1.html')
        # Click Keep Changes.
        head_page_overrides.answer(self, KEEP_HOME)
        self.check(self.home_page_url().endswith('ext1.html'),
                   'The homepage is still the first extension')
        head.close_window(self, head.window_of(self, page))

        page = head.open_window(self)
        self.is_(head_page_overrides.location(page), f'moz-extension://{ext1.id}/ext1.html',
                 'A new window opens the home page')
        head_page_overrides.check_no_dialog(self, KEEP_HOME, 'The confirmation is kept')
        head.close_window(self, head.window_of(self, page))
        ext1.unload()
        ext2.unload()

    def check_private_window(self, extension):
        """testHomePageWindow({options: {private: true}, expectPanel: false}):
        the Home button of a private window opens another page than the
        add-on's, and nothing asks about it."""
        page = head.open_private_window(self)
        new_tab_page = head_page_overrides.location(page)
        self.load_url(page, 'chrome://version/')
        head_page_overrides.click_home(self, page, new_tab_page)
        self.check(extension.id not in head_page_overrides.location(page),
                   'home page not used in private window')
        head_page_overrides.check_no_dialog(self, KEEP_HOME, 'No panel in a private window')
        head.close_window(self, head.window_of(self, page))

    def test_08_overriding_home_page_incognito_not_allowed(self):
        extension = self.home_extension('/home.html')
        extension.startup()

        tab = self.open_tab('about:blank')
        head_page_overrides.click_home(self, tab, f'{extension.id}/home.html')
        head_page_overrides.answer(self, KEEP_HOME)
        self.browser.close_target(tab)

        self.check_private_window(extension)
        extension.unload()

    def test_09_overriding_home_page_incognito_spanning(self):
        extension = self.home_extension('home.html', incognito_override='spanning')
        extension.startup()
        page = head.open_private_window(self)
        head_page_overrides.click_home(self, page, f'{extension.id}/home.html')
        head_page_overrides.answer(self, KEEP_HOME)
        head.close_window(self, head.window_of(self, page))
        extension.unload()

    def check_overriding_home_page_open(self, manifest_version):
        """_test_overriding_home_page_open(): any add-on opens the home page of
        another one, which doesn't name it in web_accessible_resources."""
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'manifest_version': manifest_version,
                'chrome_settings_overrides': {'homepage': 'home.html'},
                'name': 'homepage provider',
                'browser_specific_settings': {'gecko': {'id': 'homepage@mochitest'}},
            },
            files={
                'home.html': '<h1>Home Page!</h1><pre id="result"></pre>'
                             '<script src="home.js"></script>',
                'home.js': 'document.querySelector("#result").textContent = "homepage loaded";',
            })
        extension.startup()
        url = f'chrome-extension://{extension.id}/home.html'

        # ensure it works and deal with initial panel prompt.
        tab = self.open_tab('about:blank')
        head_page_overrides.click_home(self, tab, f'{extension.id}/home.html')
        head_page_overrides.answer(self, KEEP_HOME)
        self.is_(tab.eval('document.querySelector("#result").textContent'), 'homepage loaded',
                 'Overridden homepage loaded successfully')
        self.browser.close_target(tab)

        # Extension used to open the homepage in a new window.
        opener = self.load_extension(
            manifest={'permissions': ['tabs']},
            background=JS("""async function background() {
      let win;
      browser.tabs.onUpdated.addListener(async (tabId, changeInfo, tab) => {
        if (tab.windowId !== win.id || tab.status !== "complete") {
          return;
        }
        browser.test.sendMessage("created", tab.url);
      });
      browser.test.onMessage.addListener(async msg => {
        if (msg == "create") {
          win = await browser.windows.create({});
          browser.test.assertTrue(
            win.id !== browser.windows.WINDOW_ID_NONE,
            "New window was created."
          );
        }
      });
    }"""))
        opener.startup()
        opener.send_message('create')
        self.is_(opener.await_message('created'), url, 'The homepage is set')

        page = self.browser.page(f'{extension.id}/home.html')
        self.is_(page.eval('document.querySelector("#result").textContent'), 'homepage loaded',
                 'Overridden homepage loaded as expected')
        head.close_window(self, head.window_of(self, page))
        opener.unload()
        extension.unload()

    def test_11_overriding_home_page_open_mv2(self):
        self.check_overriding_home_page_open(2)

    def test_12_overriding_home_page_open_mv3(self):
        self.check_overriding_home_page_open(3)
