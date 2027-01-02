"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_search_favicon.js.

The add-ons' manifests are Firefox's, as they are. The icons that the files hold
are real images, since a renderer decodes them here: Firefox's test has the
bytes "Fake icon data". The add-on calls search.get() when the test asks, until
the browser has drawn the other add-on's icon.

Where Firefox gives an engine without a keyword no alias, its site is its
keyword here, with a number when two engines have the same site. The icon on the
web is a real one from a local server, so that it comes as a data: URL, where
Firefox's test sees the web address of one that can't load.

Left out: test_app_provided_return_data_uris, for an engine of Gecko's own."""

from extension_test_utils import JS, FirefoxTest
from harness import wait_for
from test_google_lens import png

HTTP_ICON_URL = 'http://example.org/ico.png'


class SearchFaviconTest(FirefoxTest):
    hosts = ('example.org',)
    routes = {'/ico.png': (200, {'Content-Type': 'image/png'}, png(16))}

    def load_engine(self, name, search_url, favicon_url, **options):
        return self.load_extension(
            manifest={
                **options.pop('manifest', {}),
                'chrome_settings_overrides': {'search_provider': {
                    'name': name, 'search_url': search_url, 'favicon_url': favicon_url}},
            },
            use_addon_manager='temporary', **options)

    def test_search_favicon(self):
        search_ext = self.load_engine('Engine Only', 'https://example.com/', 'someFavicon.png',
                                      files={'someFavicon.png': png(16)})
        with_bad_icon = self.load_engine('Bad Icon', 'https://example.net/', 'iDoNotExist.png')
        with_http_icon = self.load_engine('HTTP Icon', 'https://example.org/', HTTP_ICON_URL)
        extension = self.load_engine(
            'My Engine', 'https://example.org/', 'myFavicon.png',
            manifest={'permissions': ['search']},
            files={'myFavicon.png': png(16)},
            background=JS('''function background() {
      browser.test.onMessage.addListener(async () => {
      let engines = await browser.search.get();
      browser.test.sendMessage("engines", {
        badEngine: engines.find(engine => engine.name === "Bad Icon"),
        httpEngine: engines.find(engine => engine.name === "HTTP Icon"),
        myEngine: engines.find(engine => engine.name === "My Engine"),
        otherEngine: engines.find(engine => engine.name === "Engine Only"),
      });
      });
    }'''))
        search_ext.startup()
        with_bad_icon.startup()
        with_http_icon.startup()
        extension.startup()

        def with_icon():
            extension.send_message('get')
            engines = extension.await_message('engines')
            return engines if (
                'favIconUrl' in engines['otherEngine']
                and engines['httpEngine'].get('favIconUrl', '').startswith('data:')) else None

        engines = wait_for(with_icon, timeout=30, interval=0.5, what="the other add-ons' icons")

        # An extension's own icon can surely be accessed by the extension, so
        # its favIconUrl can be the add-on's URL itself.
        self.assertEqual(engines['myEngine'], {
            'name': 'My Engine', 'isDefault': False, 'alias': 'example.org2',
            'favIconUrl': f'chrome-extension://{extension.id}/myFavicon.png',
        })
        # favIconUrl of other engines need to be in base64-encoded form.
        icon = engines['otherEngine'].pop('favIconUrl')
        self.assertTrue(icon.startswith('data:image/png;base64,'), icon)
        self.assertEqual(engines['otherEngine'], {
            'name': 'Engine Only', 'isDefault': False, 'alias': 'example.com'})
        icon = engines['httpEngine'].pop('favIconUrl')
        self.assertTrue(icon.startswith('data:image/png;base64,'), icon)
        self.assertEqual(engines['httpEngine'], {
            'name': 'HTTP Icon', 'isDefault': False, 'alias': 'example.org'})
        # When the favicon does not exist, the favIconUrl must be unset.
        self.assertEqual(engines['badEngine'], {
            'name': 'Bad Icon', 'isDefault': False, 'alias': 'example.net'})

        extension.unload()
        search_ext.unload()
        with_bad_icon.unload()
        with_http_icon.unload()
