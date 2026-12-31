"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_settings_overrides_default_search.js.

Use built-in engines from Settings for Firefox's three test engines.
Removing a built-in from Settings is Firefox's engine.hidden. Check for
the settings override dialog where Firefox asks about an external engine.
Leave out Gecko's telemetry, the ExtensionSettingsStore entry, and the
doorhanger's icon attribute."""

from extension_test_utils import FirefoxTest
from firefox import head
from firefox.head_search import alternative_engines, default_engine, engines, make_default, search_prompt
from test_google_lens import png


class DefaultSearchTest(FirefoxTest):
    def setUp(self):
        super().setUp()
        self.original = default_engine(self)
        self.first, self.second = alternative_engines(self)[:2]

    def start(self, name, number=1, external=False):
        manifest = {
            'browser_specific_settings': {'gecko': {'id': f'extension{number}@mozilla.com'}},
            'chrome_settings_overrides': {'search_provider': {
                'name': name, 'search_url': 'https://example.com/?q={searchTerms}', 'is_default': True,
            }},
        }
        files = {}
        if external:
            manifest['icons'] = {'48': 'icon.png', '96': 'icon@2x.png'}
            files = {'icon.png': png(48), 'icon@2x.png': png(96)}
        extension = self.load_extension(manifest=manifest, files=files)
        extension.startup()
        if not external:
            self.expect(name)
        return extension

    def expect(self, name):
        self.is_(default_engine(self), name, f'Default engine is {name}')

    def test_extension_setting_default_engine(self):
        extension = self.start(self.first)
        extension.unload()
        self.expect(self.original)

    def test_hidden_engine(self):
        name = self.first
        engine = engines(self)[name]
        page = self.open_tab('chrome://settings/searchEngines')
        page.eval(f"chrome.send('removeSearchEngine', [{engine['id']!r}])")
        self.browser.close_target(page)
        self.assertNotIn(name, engines(self))
        extension = self.start(name, external=True)
        self.expect(self.original)
        extension.unload()
        self.expect(self.original)

    def test_external_engine(self):
        name = 'Example Engine'
        extension = self.start(name, external=True)
        search_prompt(self, False)
        self.expect(self.original)
        extension.unload()
        extension = self.start(name, external=True)
        search_prompt(self, True)
        self.expect(name)
        extension.set_enabled(False)
        self.expect(self.original)
        extension.set_enabled(True)
        search_prompt(self, True)
        self.expect(name)
        extension.unload()
        self.expect(self.original)
        window = head.open_new_browser_window(self)
        extension = self.start(name, external=True)
        search_prompt(self, None)
        head.close_window(self, window)
        self.expect(self.original)
        extension.unload()

    def test_multiple_engines(self):
        one = self.start(self.first)
        two = self.start(self.second, 2)
        two.unload()
        self.expect(self.first)
        one.unload()
        self.expect(self.original)

    def test_multiple_engines_reversed(self):
        one = self.start(self.first)
        two = self.start(self.second, 2)
        one.unload()
        self.expect(self.second)
        two.unload()
        self.expect(self.original)

    def test_user_change(self):
        one = self.start(self.first)
        make_default(self, self.second)
        one.unload()
        self.expect(self.second)
        make_default(self, self.original)

    def test_user_change_with_disabling(self):
        one = self.start(self.first)
        make_default(self, self.second)
        self.expect(self.second)
        one.set_enabled(False)
        self.expect(self.second)
        one.set_enabled(True)
        self.expect(self.second)
        one.unload()
        make_default(self, self.original)

    def test_first_disabled_before_second(self):
        one = self.start(self.first)
        one.set_enabled(False)
        self.expect(self.original)
        two = self.start(self.second, 2)
        one.set_enabled(True)
        self.expect(self.second)
        two.unload()
        one.unload()
        self.expect(self.original)

    def test_first_disabled(self):
        one = self.start(self.first)
        two = self.start(self.second, 2)
        one.set_enabled(False)
        self.expect(self.second)
        one.set_enabled(True)
        self.expect(self.second)
        two.unload()
        one.unload()
        self.expect(self.original)

    def test_second_disabled(self):
        one = self.start(self.first)
        two = self.start(self.second, 2)
        two.set_enabled(False)
        self.expect(self.first)
        two.set_enabled(True)
        self.expect(self.second)
        two.unload()
        self.expect(self.first)
        one.unload()
        self.expect(self.original)
