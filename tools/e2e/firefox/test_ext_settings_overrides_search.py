"""Port of Firefox's
browser/components/extensions/test/xpcshell/test_ext_settings_overrides_search.js.

The add-ons' manifests are Firefox's, as they are; the icons that one names are
real files here, without which this browser loads no add-on. Firefox's test asks Gecko's
SearchService for the engine and the addresses it makes; here they are the
engine's in Settings, where "%s" stands for the search's words.

What differs: where Firefox refuses an add-on whose search_url or suggest_url
isn't https or this computer's, this browser loads it, without the engine or
without its suggestions. The engine has one icon, for 32 pixels.

Left out: the engine's place in the list (moveEngine()), which Settings here
doesn't let the user change; the POST data, which Settings doesn't show; and
the refusal of a web address as favicon_url in Manifest V3, which this browser
takes."""

from extension_test_utils import FirefoxTest
from firefox.head_search import default_engine, engines, make_default
from test_google_lens import png

SEARCH_URL = 'https://example.com/?search={searchTerms}'
SUGGEST_URL = 'https://example.com/?suggest={searchTerms}'
SHOWN_SEARCH_URL = 'https://example.com/?search=%s'
SHOWN_SUGGEST_URL = 'https://example.com/?suggest=%s'


class SettingsOverridesSearchTest(FirefoxTest):

    def load_engine(self, manifest=None, files=None, **provider):
        """An add-on with the engine MozSearch, started."""
        extension = self.load_extension(
            manifest={'chrome_settings_overrides': {'search_provider': {
                'name': 'MozSearch', 'keyword': 'MozSearch', 'search_url': SEARCH_URL,
                **provider}}, **(manifest or {})},
            files=files, use_addon_manager='temporary')
        extension.startup()
        return extension

    def unload_engine(self, extension):
        extension.unload()
        self.assertNotIn('MozSearch', engines(self), 'Engine should not exist')

    def test_01_extension_adding_engine(self):
        ext1 = self.load_engine(manifest={'icons': {'16': 'foo.ico', '32': 'foo32.ico'}},
                                files={'foo.ico': png(16), 'foo32.ico': png(32)},
                                suggest_url=SUGGEST_URL)
        engine = engines(self)['MozSearch']
        self.assertEqual(engine['iconURL'], f'chrome-extension://{ext1.id}/foo32.ico')
        self.assertEqual(engine['url'], SHOWN_SEARCH_URL)
        self.assertEqual(engine['suggestionsUrl'], SHOWN_SUGGEST_URL)
        self.unload_engine(ext1)

    def test_02_extension_adding_engine_with_spaces(self):
        ext1 = self.load_engine(name='MozSearch     ',
                                search_url='https://example.com/?q={searchTerms}')
        self.assertIn('MozSearch', engines(self), 'Engine should exist.')
        self.unload_engine(ext1)

    def test_03_upgrade_default_position_engine(self):
        first = default_engine(self)
        gecko = {'gecko': {'id': 'testengine@mozilla.com'}}
        self.load_engine(manifest={'browser_specific_settings': gecko, 'version': '0.1'},
                         search_url='https://example.com/?q={searchTerms}')
        make_default(self, 'MozSearch')

        # The same Gecko ID: an upgrade.
        ext1 = self.load_engine(manifest={'browser_specific_settings': gecko, 'version': '0.2'},
                                search_url='https://example.com/?q={searchTerms}')
        self.assertEqual(default_engine(self), 'MozSearch',
                         'Default engine should still be MozSearch')
        self.unload_engine(ext1)
        self.assertEqual(default_engine(self), first)

    def test_04_extension_get_params(self):
        ext1 = self.load_engine(search_url_get_params='foo=bar&bar=foo', suggest_url=SUGGEST_URL,
                                suggest_url_get_params='foo=bar&bar=foo')
        engine = engines(self)['MozSearch']
        self.assertEqual(engine['url'], f'{SHOWN_SEARCH_URL}&foo=bar&bar=foo')
        self.assertEqual(engine['suggestionsUrl'], f'{SHOWN_SUGGEST_URL}&foo=bar&bar=foo')
        self.unload_engine(ext1)

    def test_05_extension_post_params(self):
        ext1 = self.load_engine(search_url_post_params='foo=bar&bar=foo', suggest_url=SUGGEST_URL,
                                suggest_url_post_params='foo=bar&bar=foo')
        engine = engines(self)['MozSearch']
        self.assertEqual(engine['url'], SHOWN_SEARCH_URL)
        self.assertEqual(engine['suggestionsUrl'], SHOWN_SUGGEST_URL)
        self.unload_engine(ext1)

    def test_06_extension_no_query_params(self):
        ext1 = self.load_engine(search_url='https://example.com/{searchTerms}',
                                suggest_url='https://example.com/suggest/{searchTerms}')
        engine = engines(self)['MozSearch']
        self.assertEqual(engine['url'], 'https://example.com/%s')
        self.assertEqual(engine['suggestionsUrl'], 'https://example.com/suggest/%s')
        self.unload_engine(ext1)

    def check_empty_suggest_url(self, get_params):
        ext1 = self.load_engine(
            manifest={'default_locale': 'en'},
            files={'_locales/en/messages.json': {
                'suggestUrl': {'message': ''}, 'suggestUrlGetParams': {'message': get_params}}},
            search_url_post_params='foo=bar&bar=foo', suggest_url='__MSG_suggestUrl__',
            suggest_url_get_params='__MSG_suggestUrlGetParams__')
        engine = engines(self)['MozSearch']
        self.assertEqual(engine['url'], SHOWN_SEARCH_URL)
        self.assertEqual(engine['suggestionsUrl'], '', 'There should be no suggest URL.')
        self.unload_engine(ext1)

    def test_07_extension_empty_suggest_url(self):
        self.check_empty_suggest_url('')

    def test_08_extension_empty_suggest_url_with_params(self):
        self.check_empty_suggest_url('abc')

    def test_09_extension_not_allow_http(self):
        ext1 = self.load_engine(search_url='http://example.com/{searchTerms}')
        self.unload_engine(ext1)
        ext1 = self.load_engine(suggest_url='http://example.com/{searchTerms}')
        self.assertEqual(engines(self)['MozSearch']['suggestionsUrl'], '')
        self.unload_engine(ext1)

    def test_10_manifest_disallows_http_localhost_prefix(self):
        for url in ('http://localhost.example.com', 'http://localhost.example.com/',
                    'http://127.0.0.1.example.com/', 'http://localhost:1234@example.com/'):
            with self.subTest(url):
                ext1 = self.load_engine(search_url=url)
                self.assertNotIn('MozSearch', engines(self))
                ext1.unload()

    def test_11_manifest_allow_http_for_localhost(self):
        for url in ('http://localhost', 'http://localhost/', 'http://localhost:/',
                    'http://localhost:1/', 'http://localhost:65535/',
                    'http://127.0.0.1', 'http://127.0.0.1:', 'http://127.0.0.1:/',
                    'http://127.0.0.1/', 'http://127.0.0.1:80/',
                    'http://[::1]', 'http://[::1]:', 'http://[::1]:/', 'http://[::1]/',
                    'http://[::1]:80/'):
            with self.subTest(url):
                ext1 = self.load_engine(search_url=url, suggest_url=url)
                self.assertIn('MozSearch', engines(self))
                ext1.unload()

    def test_12_extension_allow_http_for_localhost(self):
        ext1 = self.load_engine(search_url='http://localhost/{searchTerms}',
                                suggest_url='http://localhost/suggest/{searchTerms}')
        self.assertIn('MozSearch', engines(self), 'Engine should exist.')
        self.unload_engine(ext1)

    def test_13_search_favicon_mv3(self):
        ext1 = self.load_engine(manifest={'manifest_version': 3}, favicon_url='/icon.png')
        self.assertEqual(engines(self)['MozSearch']['iconURL'],
                         f'chrome-extension://{ext1.id}/icon.png')
        self.unload_engine(ext1)
