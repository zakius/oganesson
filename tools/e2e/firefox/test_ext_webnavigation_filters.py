"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_webnavigation_filters.html.

The add-ons' code is Firefox's, as it is. The window that the test opens is a
tab here."""

from extension_test_utils import JS
from firefox import head_webNavigation
from firefox.head_webNavigation import MOCHITEST

# Each scenario's url, and its okFilter and failFilter pairs.
TEST_FILTER_SCENARIOS = [
    ('https://example.net/browser', [
        # schemes
        ([{'schemes': ['https']}], [{'schemes': ['http']}]),
        # ports
        ([{'ports': [80, 22, 443]}], [{'ports': [81, 82, 83]}]),
        ([{'ports': [22, 443, [10, 80]]}], [{'ports': [22, 23, [81, 100]]}]),
        # multiple criteria in a single filter:
        # if one of the criteria is not verified, the event should not be received.
        ([{'schemes': ['https'], 'ports': [80, 22, 443]}],
         [{'schemes': ['https'], 'ports': [81, 82, 83]}]),
        ([{'hostEquals': 'example.net', 'ports': [80, 22, 443]}],
         [{'hostEquals': 'example.org', 'ports': [80, 22, 443]}]),
        # multiple urlFilters on the same listener
        # if at least one of the criteria is verified, the event should be received.
        ([{'schemes': ['http']}, {'ports': [80, 22, 443]}],
         [{'schemes': ['http']}, {'ports': [81, 82, 83]}]),
    ]),
    ('https://example.net/browser?param=1#ref', [
        # host: Equals, Contains, Prefix, Suffix
        ([{'hostEquals': 'example.net'}], [{'hostEquals': 'example.com'}]),
        ([{'hostContains': '.example'}], [{'hostContains': '.www'}]),
        ([{'hostPrefix': 'example'}], [{'hostPrefix': 'www'}]),
        ([{'hostSuffix': 'net'}], [{'hostSuffix': 'com'}]),
        # path: Equals, Contains, Prefix, Suffix
        ([{'pathEquals': '/browser'}], [{'pathEquals': '/'}]),
        ([{'pathContains': 'brow'}], [{'pathContains': 'tool'}]),
        ([{'pathPrefix': '/bro'}], [{'pathPrefix': '/tool'}]),
        ([{'pathSuffix': 'wser'}], [{'pathSuffix': 'kit'}]),
        # query: Equals, Contains, Prefix, Suffix
        ([{'queryEquals': 'param=1'}], [{'queryEquals': 'wrongparam=2'}]),
        ([{'queryContains': 'param'}], [{'queryContains': 'wrongparam'}]),
        ([{'queryPrefix': 'param='}], [{'queryPrefix': 'wrong'}]),
        ([{'querySuffix': '=1'}], [{'querySuffix': '=2'}]),
        # urlMatches, originAndPathMatches
        # Firefox's strings have "\?" and "\/", which are "?" and "/" in JS.
        ([{'urlMatches': 'example.net/.*?param=1'}],
         [{'urlMatches': 'example.net/.*?wrongparam=2'}]),
        ([{'originAndPathMatches': 'example.net/browser'}],
         [{'originAndPathMatches': 'example.net/.*?param=1'}]),
    ]),
]

EVENTS = [
    'onBeforeNavigate',
    'onCommitted',
    'onDOMContentLoaded',
    'onCompleted',
]


class WebNavigationFiltersTest(head_webNavigation.MochitestTest):

    def test_01_webnav_unresolved_uri_on_expected_URI_scheme(self):
        extension = self.load_extension(
            manifest={
                'permissions': [
                    'webNavigation',
                ],
            },
            background=JS('''function background() {
    let listeners = [];

    function cleanupTestListeners() {
      browser.test.log(`Cleanup previous test event listeners`);
      for (let {event, listener} of listeners.splice(0)) {
        browser.webNavigation[event].removeListener(listener);
      }
    }

    function createTestListener(event, fail, urlFilter) {
      return new Promise(resolve => {
        function listener(details) {
          let log = JSON.stringify({url: details.url, urlFilter});
          if (fail) {
            browser.test.fail(`Got an unexpected ${event} on the failure listener: ${log}`);
          } else {
            browser.test.succeed(`Got the expected ${event} on the success listener: ${log}`);
          }

          resolve();
        }

        browser.webNavigation[event].addListener(listener, {url: urlFilter});
        listeners.push({event, listener});
      });
    }

    browser.test.onMessage.addListener((msg, events, data) => {
      if (msg !== "test-filters") {
        return;
      }

      let promises = [];

      for (let {okFilter, failFilter} of data.filters) {
        for (let event of events) {
          promises.push(
            Promise.race([
              createTestListener(event, false, okFilter),
              createTestListener(event, true, failFilter),
            ]));
        }
      }

      Promise.all(promises).catch(e => {
        browser.test.fail(`Error: ${e} :: ${e.stack}`);
      }).then(() => {
        cleanupTestListeners();
        browser.test.sendMessage("test-filter-next");
      });

      browser.test.sendMessage("test-filter-ready");
    });
  }'''))

        extension.startup()

        win = self.open_tab('about:blank')

        for url, filters in TEST_FILTER_SCENARIOS:
            self.load_url(win, 'about:blank')

            data = {'url': url, 'filters': [{'okFilter': ok, 'failFilter': fail}
                                            for ok, fail in filters]}
            extension.send_message('test-filters', EVENTS, data)
            extension.await_message('test-filter-ready')

            self.set_location(win, url)

            extension.await_message('test-filter-next')

        # WebNavigation event filters test onReferenceFragmentUpdated scenario

        base = f'http://mochi.test:8888{MOCHITEST}'
        url = f'{base}file_WebNavigation_page3.html'
        data = {'filters': [{'okFilter': [{'urlContains': '_page3.html'}],
                             'failFilter': [{'ports': [444]}]}]}

        extension.send_message('test-filters', ['onCompleted'], data)
        extension.await_message('test-filter-ready')
        self.set_location(win, url)
        extension.await_message('test-filter-next')

        extension.send_message('test-filters', ['onReferenceFragmentUpdated'], data)
        extension.await_message('test-filter-ready')
        self.set_location(win, f'{url}#ref1')
        extension.await_message('test-filter-next')

        # WebNavigation event filters test onHistoryStateUpdated scenario

        extension.send_message('test-filters', ['onHistoryStateUpdated'], data)
        extension.await_message('test-filter-ready')

        win.eval(f'history.pushState({{}}, "", "{base}pushState_page3.html")')
        extension.await_message('test-filter-next')

        extension.unload()

        self.browser.close_target(win)

    def test_02_webnav_empty_filter_validation_error(self):
        extension = self.load_extension(
            manifest={
                'permissions': [
                    'webNavigation',
                ],
            },
            background=JS('''function background() {
    let catchedException;

    try {
      browser.webNavigation.onCompleted.addListener(
        // Empty callback (not really used)
        () => {},
        // Empty filter (which should raise a validation error exception).
        {url: []}
      );
    } catch (e) {
      catchedException = e;
      browser.test.log(`Got an exception`);
    }

    if (catchedException &&
        catchedException.message.includes("Type error for parameter filters") &&
        catchedException.message.includes("Array requires at least 1 items; you have 0")) {
      browser.test.notifyPass("webNav.emptyFilterValidationError");
    } else {
      browser.test.notifyFail("webNav.emptyFilterValidationError");
    }
  }'''))

        extension.startup()

        extension.await_finish('webNav.emptyFilterValidationError')

        extension.unload()
