"""Port of Firefox's
browser/components/extensions/test/xpcshell/test_ext_settings_overrides_defaults.js.

Use the browser's own engines in place of MozParamsTest and
MozParamsTest2. Check both URLs in Settings. This browser has no Remote
Settings allowlist for the second add-on. Keep the checks of the overrides
that Firefox allows it to make."""

from extension_test_utils import FirefoxTest
from firefox.head_search import alternative_engines, default_engine, engines
from test_google_lens import png

SEARCH = 'https://example.com/?q={searchTerms}&foo=myparams'
SUGGEST = 'https://example.com/fake/suggest/'
PARAMS = 'q={searchTerms}&type=list2'


class SettingsOverridesDefaultsTest(FirefoxTest):
    def start(self, allowed):
        self.original = default_engine(self)
        self.name = alternative_engines(self)[0]
        self.before = engines(self)[self.name]
        manifest = {'chrome_settings_overrides': {'search_provider': {
            'is_default': True, 'name': self.name, 'keyword': 'MozSearch',
            'search_url': SEARCH, 'suggest_url': SUGGEST, 'suggest_url_get_params': PARAMS,
        }}}
        if allowed:
            manifest['browser_specific_settings'] = {'gecko': {'id': 'test@thirdparty.example.com'}}
            manifest['icons'] = {'16': 'foo.ico'}
        extension = self.load_extension(manifest=manifest, files={'foo.ico': png(16)},
                                        use_addon_manager='permanent' if allowed else 'temporary')
        extension.startup()
        return extension

    def check_engine(self, default, overridden=False):
        self.is_(default_engine(self), default, 'Expected default engine')
        engine = engines(self)[self.name]
        search = SEARCH.replace('{searchTerms}', '%s') if overridden else self.before['url']
        suggest = ((SUGGEST + '?' + PARAMS).replace('{searchTerms}', '%s') if overridden
                   else self.before['suggestionsUrl'])
        self.is_(engine['url'], search, 'Search submission URL')
        self.is_(engine['suggestionsUrl'], suggest, 'Search suggestion URL')

    def test_changing_to_app_provided_default(self):
        extension = self.start(False)
        self.check_engine(self.name)
        extension.unload()
        self.is_(default_engine(self), self.original, 'Reverted to the original default engine')

    def test_overriding_app_provided_default(self):
        extension = self.start(True)
        self.check_engine(self.name, True)
        extension.set_enabled(False)
        self.check_engine(self.original)
        extension.set_enabled(True)
        self.check_engine(self.name, True)
        extension.unload()
        self.check_engine(self.original)
