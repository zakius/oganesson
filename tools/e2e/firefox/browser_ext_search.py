"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_search.js.

The add-ons' code is Firefox's, with these changes. The engine searches a local
server at http://localhost, which Firefox's schema takes too, in place of
https://example.org. test_search ignores the load of the new tab page, which a
tab of tabs.create({}) shows here, as it ignores about:blank. Chromium's tab IDs
have 32 bits, so the invalid one is the highest of those.

Left out: that search.get() is as long as Gecko's list of engines; that the
address bar loses the focus; and that the default engine's request has the
add-on as its originUrl, since the search is the browser's own navigation."""

import json

from extension_test_utils import JS, FirefoxTest
from firefox.head_search import default_engine

SEARCH_TERM = 'test'


class SearchTest(FirefoxTest):
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<title>Results</title>')}

    @property
    def search_url(self):
        return self.server.url('/?q={searchTerms}', host='localhost')

    @property
    def search_provider(self):
        return {'search_provider': {'name': 'Search Test', 'search_url': self.search_url}}

    def test_01_search(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['search', 'tabs'],
                'chrome_settings_overrides': self.search_provider,
            },
            background=JS('''async function background() {
    const SEARCH_TERM = %s;
    browser.test.onMessage.addListener(async (msg, tabIds) => {
      if (msg !== "removeTabs") {
        return;
      }

      await browser.tabs.remove(tabIds);
      browser.test.sendMessage("onTabsRemoved");
    });

    function awaitSearchResult() {
      return new Promise(resolve => {
        async function listener(tabId, info, changedTab) {
          if (!changedTab.url.startsWith("http://localhost")) {
            // Ignore events related to the initial tab open.
            return;
          }

          if (info.status === "complete") {
            browser.tabs.onUpdated.removeListener(listener);
            resolve({ tabId, url: changedTab.url });
          }
        }

        browser.tabs.onUpdated.addListener(listener);
      });
    }

    let engines = await browser.search.get();
    browser.test.sendMessage("engines", engines);

    // Search with no tabId
    browser.search.search({ query: SEARCH_TERM + "1", engine: "Search Test" });
    let result = await awaitSearchResult();
    browser.test.sendMessage("searchLoaded", result);

    // Search with tabId
    let tab = await browser.tabs.create({});
    browser.search.search({
      query: SEARCH_TERM + "2",
      engine: "Search Test",
      tabId: tab.id,
    });
    result = await awaitSearchResult();
    browser.test.assertEq(result.tabId, tab.id, "Page loaded in right tab");
    browser.test.sendMessage("searchLoaded", result);
  }''' % json.dumps(SEARCH_TERM)),
            use_addon_manager='temporary')
        extension.startup()

        addon_engines = extension.await_message('engines')
        defaults = [engine['name'] for engine in addon_engines if engine['isDefault']]
        self.assertEqual(defaults, [default_engine(self)], 'Default engine is correct')

        result1 = extension.await_message('searchLoaded')
        self.assertEqual(result1['url'],
                         self.search_url.replace('{searchTerms}', SEARCH_TERM + '1'),
                         'Loaded page matches search')
        result2 = extension.await_message('searchLoaded')
        self.assertEqual(result2['url'],
                         self.search_url.replace('{searchTerms}', SEARCH_TERM + '2'),
                         'Loaded page matches search')

        extension.send_message('removeTabs', [result1['tabId'], result2['tabId']])
        extension.await_message('onTabsRemoved')
        extension.unload()

    def test_02_search_default_engine(self):
        extension = self.load_extension(
            manifest={'permissions': ['search']},
            background=JS('''function background() {
      browser.test.onMessage.addListener((msg, tabId) => {
        browser.test.assertEq(msg, "search");
        browser.search.search({ query: "searchTermForDefaultEngine", tabId });
      });
    }'''),
            use_addon_manager='temporary')

        # Another add-on blocks the search request, so that there is no
        # outbound network activity, and sees it as a normal request.
        extension_with_observer = self.load_extension(
            manifest={'permissions': ['webRequest', 'webRequestBlocking', '*://*/*']},
            background=JS('''async function background() {
      let tab = await browser.tabs.create({ url: "about:blank" });
      browser.webRequest.onBeforeRequest.addListener(
        details => {
          browser.test.log(`Intercepted request ${JSON.stringify(details)}`);
          browser.tabs.remove(tab.id).then(() => {
            browser.test.sendMessage("detectedSearch", details);
          });
          return { cancel: true };
        },
        {
          tabId: tab.id,
          types: ["main_frame"],
          urls: ["*://*/*"],
        },
        ["blocking"]
      );
      browser.test.sendMessage("ready", tab.id);
    }'''))
        extension.startup()
        extension_with_observer.startup()
        tab_id = extension_with_observer.await_message('ready')

        extension.send_message('search', tab_id)
        request_details = extension_with_observer.await_message('detectedSearch')
        extension.unload()
        extension_with_observer.unload()

        self.assertIn('searchTermForDefaultEngine', request_details['url'])

    def test_03_search_disposition(self):
        search_extension = self.load_extension(
            manifest={'chrome_settings_overrides': self.search_provider},
            use_addon_manager='temporary')
        extension = self.load_extension(
            manifest={'permissions': ['search', 'tabs']},
            background=JS('''async function background() {
    let resolvers = {};

    function tabListener(tabId, changeInfo, tab) {
      if (tab.url == "about:blank") {
        // Ignore events related to the initial tab open.
        return;
      }

      if (changeInfo.status === "complete") {
        let query = new URL(tab.url).searchParams.get("q");
        let resolver = resolvers[query];
        browser.test.assertTrue(resolver, `Found resolver for ${tab.url}`);
        browser.test.assertTrue(
          resolver.resolve,
          `${query} was not resolved yet`
        );
        resolver.resolve({
          tabId,
          windowId: tab.windowId,
        });
        resolver.resolve = null; // resolve can be used only once.
      }
    }
    browser.tabs.onUpdated.addListener(tabListener);

    async function awaitSearchResult(args) {
      resolvers[args.query] = {};
      resolvers[args.query].promise = new Promise(
        _resolve => (resolvers[args.query].resolve = _resolve)
      );
      await browser.search.search({ ...args, engine: "Search Test" });
      let searchResult = await resolvers[args.query].promise;
      return searchResult;
    }

    const firstTab = await browser.tabs.create({
      active: true,
      url: "about:blank",
    });

    // Search in new tab (testing default disposition)
    let result = await awaitSearchResult({
      query: "DefaultDisposition",
    });
    browser.test.assertFalse(
      result.tabId === firstTab.id,
      "Query ran in new tab"
    );
    browser.test.assertEq(
      result.windowId,
      firstTab.windowId,
      "Query ran in current window"
    );
    await browser.tabs.remove(result.tabId); // Cleanup

    // Search in new tab
    result = await awaitSearchResult({
      query: "NewTab",
      disposition: "NEW_TAB",
    });
    browser.test.assertFalse(
      result.tabId === firstTab.id,
      "Query ran in new tab"
    );
    browser.test.assertEq(
      result.windowId,
      firstTab.windowId,
      "Query ran in current window"
    );
    await browser.tabs.remove(result.tabId); // Cleanup

    // Search in current tab
    result = await awaitSearchResult({
      query: "CurrentTab",
      disposition: "CURRENT_TAB",
    });
    browser.test.assertDeepEq(
      {
        tabId: firstTab.id,
        windowId: firstTab.windowId,
      },
      result,
      "Query ran in current tab in current window"
    );

    // Search in a specific tab
    let newTab = await browser.tabs.create({
      active: false,
      url: "about:blank",
    });
    result = await awaitSearchResult({
      query: "SpecificTab",
      tabId: newTab.id,
    });
    browser.test.assertDeepEq(
      {
        tabId: newTab.id,
        windowId: firstTab.windowId,
      },
      result,
      "Query ran in specific tab in current window"
    );
    await browser.tabs.remove(newTab.id); // Cleanup

    // Search in a new window
    result = await awaitSearchResult({
      query: "NewWindow",
      disposition: "NEW_WINDOW",
    });
    browser.test.assertFalse(
      result.windowId === firstTab.windowId,
      "Query ran in new window"
    );
    await browser.windows.remove(result.windowId); // Cleanup
    await browser.tabs.remove(firstTab.id); // Cleanup

    // Make sure tabId and disposition can't be used together
    await browser.test.assertRejects(
      browser.search.search({
        query: " ",
        tabId: 1,
        disposition: "NEW_WINDOW",
      }),
      "Cannot set both 'disposition' and 'tabId'",
      "Should not be able to set both tabId and disposition"
    );

    // Make sure we reject if an invalid tabId is used
    await browser.test.assertRejects(
      browser.search.search({
        query: " ",
        tabId: 2 ** 31 - 1,
      }),
      /Invalid tab ID/,
      "Should not be able to set an invalid tabId"
    );

    browser.test.notifyPass("disposition");
  }'''))
        search_extension.startup()
        extension.startup()
        extension.await_finish('disposition')
        extension.unload()
        search_extension.unload()
