"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_webNavigation_urlbar_transitions.js.

The add-ons' code is Firefox's, as it is. The test types into the address bar
and clicks on its suggestions (OmniboxResultView). A bookmark's keyword, which
this browser doesn't have, is the shortcut of a site search in Settings, with
Firefox's keyword, name and address.

Firefox's test engine sends a search to http://mochi.test:8888/, without the
words. A default engine here has the words in its address, so this one's
results page redirects there. The test has no suggestions from the engine:
Firefox's clicks the first row, the search for what was typed."""

import json

from extension_test_utils import JS, FirefoxTest
from firefox import head_search, head_webNavigation
from harness import wait_for

HTML = {'Content-Type': 'text/html'}


class WebNavigationUrlbarTransitionsTest(FirefoxTest):
    hosts = ('example.com', 'mochi.test')
    routes = {
        '/': (200, HTML, b'<!DOCTYPE html><title>mochitest index /</title><p>index'),
        '/search': (302, {'Location': '/'}, b''),
    }
    prefs = {
        # Chromium's HTTPS-Upgrades would try https://example.com/ first.
        'https_upgrades': {'policy': {'upgrades_enabled': False}},
        # prepareSearchEngine().
        'default_search_provider_data': {'template_url_data': {
            'short_name': 'browser_searchSuggestionEngine',
            'keyword': 'searchsuggestionengine',
            'synced_guid': '0c1a6b1e-5b0f-4f5f-8d2c-6a1c0f3b9e02',
            'url': 'http://mochi.test:8888/search?q={searchTerms}',
        }},
    }

    def setUp(self):
        super().setUp()
        # Open before the add-on starts, which checks each navigation.
        self.tab = self.open_tab('about:blank')

    def start(self, background):
        extension = self.load_extension(
            background=background,
            manifest={
                'permissions': ['webNavigation'],
            })
        extension.startup()
        extension.await_message('ready')
        return extension

    def type_in_address_bar(self, text):
        """promiseAutocompleteResultPopup(): `text` typed into the address
        bar, and its suggestions, top to bottom, once they stop moving."""
        self.browser.key('ctrl+l')
        self.browser.xdotool('type', '--delay', '40', text)
        return self.browser.wait_settled(
            lambda: sorted((view for view in self.browser.views('OmniboxResultView')
                            if view.visible), key=lambda view: view.bounds['y']),
            what=f'the suggestions for {text!r}')

    def test_01_webnavigation_urlbar_typed_transitions(self):
        extension = self.start(JS('''function backgroundScript() {
    browser.webNavigation.onCommitted.addListener(msg => {
      browser.test.assertEq(
        "http://example.com/?q=typed",
        msg.url,
        "Got the expected url"
      );
      // assert from_address_bar transition qualifier
      browser.test.assertTrue(
        msg.transitionQualifiers &&
          msg.transitionQualifiers.includes("from_address_bar"),
        "Got the expected from_address_bar transitionQualifier"
      );
      browser.test.assertEq(
        "typed",
        msg.transitionType,
        "Got the expected transitionType"
      );
      browser.test.notifyPass("webNavigation.from_address_bar.typed");
    });

    browser.test.sendMessage("ready");
  }'''))

        self.type_in_address_bar('http://example.com/?q=typed')
        # Alt opens a new tab.
        self.browser.xdotool('key', 'alt+Return')

        extension.await_finish('webNavigation.from_address_bar.typed')

        extension.unload()
        self.browser.close_target(self.browser.page('http://example.com/?q=typed'))
        self.browser.close_target(self.tab)

    def test_02_webnavigation_urlbar_typed_closed_popup_transitions(self):
        extension = self.start(JS('''function backgroundScript() {
      browser.webNavigation.onCommitted.addListener(msg => {
        browser.test.assertEq(
          "http://example.com/?q=typedClosed",
          msg.url,
          "Got the expected url"
        );
        // assert from_address_bar transition qualifier
        browser.test.assertTrue(
          msg.transitionQualifiers &&
            msg.transitionQualifiers.includes("from_address_bar"),
          "Got the expected from_address_bar transitionQualifier"
        );
        browser.test.assertEq(
          "typed",
          msg.transitionType,
          "Got the expected transitionType"
        );
        browser.test.notifyPass("webNavigation.from_address_bar.typed");
      });

      browser.test.sendMessage("ready");
    }'''))

        self.type_in_address_bar('http://example.com/?q=typedClosed')
        # Closing the popup forces a different code route that handles no results
        # being displayed.
        self.browser.xdotool('key', 'Escape')
        wait_for(lambda: not any(view.visible for view in self.browser.views('OmniboxResultView')),
                 what='the suggestions to close')
        self.browser.xdotool('key', 'Return')

        extension.await_finish('webNavigation.from_address_bar.typed')

        extension.unload()
        self.browser.close_target(self.tab)

    def test_03_webnavigation_urlbar_bookmark_transitions(self):
        # "Other bookmarks", Firefox's unfiled ones.
        head_webNavigation.add_bookmark(self, '2', 'Bookmark To Click',
                                        'http://example.com/?q=bookmark')

        extension = self.start(JS('''function backgroundScript() {
    browser.webNavigation.onCommitted.addListener(msg => {
      browser.test.assertEq(
        "http://example.com/?q=bookmark",
        msg.url,
        "Got the expected url"
      );

      // assert from_address_bar transition qualifier
      browser.test.assertTrue(
        msg.transitionQualifiers &&
          msg.transitionQualifiers.includes("from_address_bar"),
        "Got the expected from_address_bar transitionQualifier"
      );
      browser.test.assertEq(
        "auto_bookmark",
        msg.transitionType,
        "Got the expected transitionType"
      );
      browser.test.notifyPass("webNavigation.from_address_bar.auto_bookmark");
    });

    browser.test.sendMessage("ready");
  }'''))

        suggestions = self.type_in_address_bar('Bookmark To Click')
        self.browser.click_view(suggestions[1])
        extension.await_finish('webNavigation.from_address_bar.auto_bookmark')

        extension.unload()
        self.browser.close_target(self.tab)

    def add_site_search(self, name, keyword, url):
        """A site search, as the user adds it in Settings > Search engines."""
        page = self.open_tab('chrome://settings/searchEngines')
        page.eval("chrome.send('searchEngineEditStarted', [null]); "
                  "chrome.send('searchEngineEditCompleted', "
                  f"{json.dumps([name, keyword, url, ''])})")
        wait_for(lambda: name in head_search.engines(self), what='the site search')
        self.browser.close_target(page)

    def test_04_webnavigation_urlbar_keyword_transition(self):
        self.add_site_search('Test Keyword', 'testkw', 'http://example.com/?q=%s')

        extension = self.start(JS('''function backgroundScript() {
    browser.webNavigation.onCommitted.addListener(msg => {
      browser.test.assertEq(
        `http://example.com/?q=search`,
        msg.url,
        "Got the expected url"
      );

      // assert from_address_bar transition qualifier
      browser.test.assertTrue(
        msg.transitionQualifiers &&
          msg.transitionQualifiers.includes("from_address_bar"),
        "Got the expected from_address_bar transitionQualifier"
      );
      browser.test.assertEq(
        "keyword",
        msg.transitionType,
        "Got the expected transitionType"
      );
      browser.test.notifyPass("webNavigation.from_address_bar.keyword");
    });

    browser.test.sendMessage("ready");
  }'''))

        suggestions = self.type_in_address_bar('testkw search')
        self.browser.click_view(suggestions[0])

        extension.await_finish('webNavigation.from_address_bar.keyword')

        extension.unload()
        self.browser.close_target(self.tab)

    def test_05_webnavigation_urlbar_search_transitions(self):
        extension = self.start(JS('''function backgroundScript() {
    browser.webNavigation.onCommitted.addListener(msg => {
      browser.test.assertEq(
        "http://mochi.test:8888/",
        msg.url,
        "Got the expected url"
      );

      // assert from_address_bar transition qualifier
      browser.test.assertTrue(
        msg.transitionQualifiers &&
          msg.transitionQualifiers.includes("from_address_bar"),
        "Got the expected from_address_bar transitionQualifier"
      );
      browser.test.assertEq(
        "generated",
        msg.transitionType,
        "Got the expected 'generated' transitionType"
      );
      browser.test.notifyPass("webNavigation.from_address_bar.generated");
    });

    browser.test.sendMessage("ready");
  }'''))

        suggestions = self.type_in_address_bar('foo')
        self.browser.click_view(suggestions[0])

        extension.await_finish('webNavigation.from_address_bar.generated')

        extension.unload()
        self.browser.close_target(self.tab)
