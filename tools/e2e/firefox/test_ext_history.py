"""Port of Firefox's
browser/components/extensions/test/xpcshell/test_ext_history.js.

The add-ons' code is Firefox's, as it is. PlacesUtils.history.insertMany() is
history.addUrl() of another add-on of this file's own, PlacesTestUtils's
isPageInDB() and visitsInDB() are its getVisits(), and history.clear() its
deleteAll(). The visits' dates are of today, not of 1999, since Chromium
removes old ones.

test_get_visits searches for the visit's own URL: the shorter one of Firefox's
test also finds another page of the same time, and either can come first.

Left out:
- PlacesUtils.isValidGuid(): Chromium's IDs are numbers.
- "Invalid value" for the address "about.config": Chromium's error is
  "Url is invalid.".
- onTitleChanged for a page that addUrl() gives another title: addUrl() fires
  no such event here (test_firefox_add_ons.FirefoxHistoryTitleTest checks it
  for pages).
- The visits of Firefox's redirect and download transitions, which addUrl()
  can't add, and "manual_subframe", which Chromium's search leaves out.
- assertPersistentListeners(), a Gecko internal.
"""

import json
import time

from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest

SINGLE_VISIT_URL = 'http://example.com/'
DOUBLE_VISIT_URL = 'http://example.com/2/'
MOZILLA_VISIT_URL = 'http://mozilla.com/'


class HistoryTest(FirefoxTest):

    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)

    def start_places(self):
        """The add-on that takes the place of PlacesUtils."""
        self.places = self.load_extension(
            manifest={'permissions': ['history']},
            background='browser.test.sendMessage("ready");')
        self.places.startup()
        self.places.await_message('ready')

    def eval_places(self, source):
        worker = self.browser.extension_background(self.places.id)
        try:
            return worker.eval(f'(async () => {{ {source} }})()')
        finally:
            worker.close()

    def clear_history(self):
        self.eval_places('await browser.history.deleteAll();')

    def insert_many(self, page_infos):
        """insertMany(): a visit of each page for each of its `dates`, in
        milliseconds."""
        details = [{'url': page['url'], 'title': page['title'], 'visitTime': date,
                    'transition': page.get('transition', 'link')}
                   for page in page_infos for date in page['dates']]
        self.eval_places(f'for (const details of {json.dumps(details)}) '
                         '{ await browser.history.addUrl(details); }')

    def visits_in_db(self, url):
        return self.eval_places(
            f'return (await browser.history.getVisits({{url: {json.dumps(url)}}})).length;')

    def test_01_delete(self):
        base_url = 'http://mozilla.com/test_history/'

        extension = self.load_extension(
            manifest={
                'permissions': ['history'],
            },
            background=JS('''function background() {
    let historyClearedCount = 0;
    let removedUrls = [];

    browser.history.onVisitRemoved.addListener(data => {
      if (data.allHistory) {
        historyClearedCount++;
        browser.test.assertEq(
          0,
          data.urls.length,
          "onVisitRemoved received an empty urls array"
        );
      } else {
        removedUrls.push(...data.urls);
      }
    });

    browser.test.onMessage.addListener((msg, arg) => {
      if (msg === "delete-url") {
        browser.history.deleteUrl({ url: arg }).then(result => {
          browser.test.assertEq(
            undefined,
            result,
            "browser.history.deleteUrl returns nothing"
          );
          browser.test.sendMessage("url-deleted");
        });
      } else if (msg === "delete-range") {
        browser.history.deleteRange(arg).then(result => {
          browser.test.assertEq(
            undefined,
            result,
            "browser.history.deleteRange returns nothing"
          );
          browser.test.sendMessage("range-deleted", removedUrls);
        });
      } else if (msg === "delete-all") {
        browser.history.deleteAll().then(result => {
          browser.test.assertEq(
            undefined,
            result,
            "browser.history.deleteAll returns nothing"
          );
          browser.test.sendMessage("history-cleared", [
            historyClearedCount,
            removedUrls,
          ]);
        });
      }
    });

    browser.test.sendMessage("ready");
  }'''))

        self.start_places()
        self.clear_history()
        extension.startup()
        extension.await_message('ready')

        # Add 5 visits for one uri and 3 visits for 3 others
        date = int(time.time() * 1000) - 3600 * 1000
        visits = []
        for i in range(4):
            dates = []
            for _ in range(5 if i == 0 else 1):
                date += 1000
                dates.append(date)
            visits.append({'url': f'{base_url}{i}', 'title': f'visit {i}', 'dates': dates})

        self.insert_many(visits)
        self.is_(self.visits_in_db(visits[0]['url']), 5,
                 '5 visits for uri found in history database')

        test_url = visits[2]['url']
        self.is_(self.visits_in_db(test_url), 1, 'expected url found in history database')

        extension.send_message('delete-url', test_url)
        extension.await_message('url-deleted')
        self.is_(self.visits_in_db(test_url), 0, 'expected url not found in history database')

        # delete 3 of the 5 visits for url 1
        extension.send_message('delete-range', {
            'startTime': visits[0]['dates'][0],
            'endTime': visits[0]['dates'][2],
        })
        removed_urls = extension.await_message('range-deleted')
        self.check(visits[0]['url'] not in removed_urls,
                   f'{visits[0]["url"]} not received by onVisitRemoved')
        self.is_(self.visits_in_db(visits[0]['url']), 2,
                 '2 visits for uri found in history database')
        self.is_(self.visits_in_db(visits[1]['url']), 1,
                 '1 visit for uri found in history database')

        # delete the rest of the visits for url 1, and the visit for url 2
        extension.send_message('delete-range', {
            'startTime': visits[0]['dates'][0],
            'endTime': visits[1]['dates'][0],
        })
        extension.await_message('range-deleted')

        self.is_(self.visits_in_db(visits[0]['url']), 0,
                 '0 visits for uri found in history database')
        self.is_(self.visits_in_db(visits[1]['url']), 0,
                 '0 visits for uri found in history database')
        self.is_(self.visits_in_db(visits[3]['url']), 1, 'expected uri found in history database')

        extension.send_message('delete-all')
        history_cleared_count, removed_urls = extension.await_message('history-cleared')
        # Firefox's 2 counts the test's own clear() after the add-on's start.
        self.is_(history_cleared_count, 1, 'onVisitRemoved called for each clearing of history')
        self.is_(len(removed_urls), 3, 'onVisitRemoved called the expected number of times')
        for visit in visits[1:3]:
            self.check(visit['url'] in removed_urls, f'{visit["url"]} received by onVisitRemoved')

        extension.unload()

    def test_02_search(self):
        reference_date = int(time.time() * 1000) - 60 * 1000
        # pages/visits to add via History.insert
        page_infos = [
            {'url': SINGLE_VISIT_URL, 'title': f'test visit for {SINGLE_VISIT_URL}',
             'dates': [reference_date - 1000]},
            {'url': DOUBLE_VISIT_URL, 'title': f'test visit for {DOUBLE_VISIT_URL}',
             'dates': [reference_date, reference_date - 2000]},
            {'url': MOZILLA_VISIT_URL, 'title': f'test visit for {MOZILLA_VISIT_URL}',
             'dates': [reference_date - 3000]},
        ]

        extension = self.load_extension(
            manifest={
                'permissions': ['history'],
            },
            background=JS('''function background(BGSCRIPT_REFERENCE_DATE) {
    const futureTime = Date.now() + 24 * 60 * 60 * 1000;

    browser.test.onMessage.addListener(() => {
      browser.history
        .search({ text: "" })
        .then(results => {
          browser.test.sendMessage("empty-search", results);
          return browser.history.search({ text: "mozilla.com" });
        })
        .then(results => {
          browser.test.sendMessage("text-search", results);
          return browser.history.search({ text: "example.com", maxResults: 1 });
        })
        .then(results => {
          browser.test.sendMessage("max-results-search", results);
          return browser.history.search({
            text: "",
            startTime: BGSCRIPT_REFERENCE_DATE - 2000,
            endTime: BGSCRIPT_REFERENCE_DATE - 1000,
          });
        })
        .then(results => {
          browser.test.sendMessage("date-range-search", results);
          return browser.history.search({ text: "", startTime: futureTime });
        })
        .then(results => {
          browser.test.assertEq(
            0,
            results.length,
            "no results returned for late start time"
          );
          return browser.history.search({ text: "", endTime: 0 });
        })
        .then(results => {
          browser.test.assertEq(
            0,
            results.length,
            "no results returned for early end time"
          );
          return browser.history.search({
            text: "",
            startTime: Date.now(),
            endTime: 0,
          });
        })
        .then(
          () => {
            browser.test.fail(
              "history.search rejects with startTime that is after the endTime"
            );
          },
          error => {
            browser.test.assertEq(
              "The startTime cannot be after the endTime",
              error.message,
              "history.search rejects with startTime that is after the endTime"
            );
          }
        )
        .then(() => {
          browser.test.notifyPass("search");
        });
    });

    browser.test.sendMessage("ready");
  }''',
                          json.dumps(reference_date)))

        def check_result(results, url, expected_count):
            result = next((result for result in results if result['url'] == url), None)
            self.check(result, f'history.search result was found for {url}')
            self.is_(result and result['visitCount'], expected_count,
                     f'history.search reports {expected_count} visit(s)')
            self.is_(result and result['title'], f'test visit for {url}',
                     'title for search result is correct')

        extension.startup()
        extension.await_message('ready')
        self.start_places()
        self.clear_history()

        self.insert_many(page_infos)

        extension.send_message('check-history')

        results = extension.await_message('empty-search')
        self.is_(len(results), 3, 'history.search with empty text returned 3 results')
        check_result(results, SINGLE_VISIT_URL, 1)
        check_result(results, DOUBLE_VISIT_URL, 2)
        check_result(results, MOZILLA_VISIT_URL, 1)

        results = extension.await_message('text-search')
        self.is_(len(results), 1, 'history.search with specific text returned 1 result')
        check_result(results, MOZILLA_VISIT_URL, 1)

        results = extension.await_message('max-results-search')
        self.is_(len(results), 1, 'history.search with maxResults returned 1 result')
        check_result(results, DOUBLE_VISIT_URL, 2)

        results = extension.await_message('date-range-search')
        self.is_(len(results), 2, 'history.search with a date range returned 2 result')
        check_result(results, DOUBLE_VISIT_URL, 2)
        check_result(results, SINGLE_VISIT_URL, 1)

        extension.await_finish('search')
        extension.unload()
        self.clear_history()

    def test_03_add_url(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['history'],
            },
            background=JS('''function background() {
    const TEST_DOMAIN = "http://example.com/";

    browser.test.onMessage.addListener((msg, testData) => {
      let [details, type] = testData;
      details.url = details.url || `${TEST_DOMAIN}${type}`;
      if (msg === "add-url") {
        details.title = `Title for ${type}`;
        browser.history
          .addUrl(details)
          .then(() => {
            return browser.history.search({ text: details.url });
          })
          .then(results => {
            browser.test.assertEq(
              1,
              results.length,
              "1 result found when searching for added URL"
            );
            browser.test.sendMessage("url-added", {
              details,
              result: results[0],
            });
          });
      } else if (msg === "expect-failure") {
        let expectedMsg = testData[2];
        browser.history.addUrl(details).then(
          () => {
            browser.test.fail(`Expected error thrown for ${type}`);
          },
          error => {
            browser.test.assertTrue(
              error.message.includes(expectedMsg),
              `"Expected error thrown when trying to add a URL with  ${type}`
            );
            browser.test.sendMessage("add-failed");
          }
        );
      }
    });

    browser.test.sendMessage("ready");
  }'''))

        self.start_places()
        self.clear_history()
        extension.startup()
        extension.await_message('ready')

        now = int(time.time() * 1000)
        iso = time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(now // 1000)) + f'.{now % 1000:03}Z'
        # A Date can't come through sendMessage() here: test_05_transition_types
        # passes one.
        for data in ([{}, 'default'],
                     [{'visitTime': now}, 'with_ms_number'],
                     [{'visitTime': iso}, 'with_iso_string'],
                     [{'transition': 'typed'}, 'valid_transition']):
            extension.send_message('add-url', data)
            results = extension.await_message('url-added')
            details, result = results['details'], results['result']
            self.is_(self.visits_in_db(details['url']), 1,
                     f'{details["url"]} found in history database')
            self.is_(result['title'], details['title'], 'URL was added with the correct title')
            if 'visitTime' in details:
                self.is_(result['lastVisitTime'], now, 'URL was added with the correct date')

        for data in ([{'transition': 'generated'}, 'an invalid transition',
                      '|generated| is not a supported transition for history'],
                     [{'visitTime': now + 1000000}, 'a future date', 'Invalid value']):
            extension.send_message('expect-failure', data)
            extension.await_message('add-failed')

        extension.unload()

    def test_04_get_visits(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['history'],
            },
            background=JS('''async function background() {
    const TEST_DOMAIN = "http://example.com/";
    const FIRST_DATE = Date.now();
    const INITIAL_DETAILS = {
      url: TEST_DOMAIN,
      visitTime: FIRST_DATE,
      transition: "link",
    };

    let visitIds = new Set();

    async function checkVisit(visit, expected) {
      visitIds.add(visit.visitId);
      browser.test.assertEq(
        expected.visitTime,
        visit.visitTime,
        "visit has the correct visitTime"
      );
      browser.test.assertEq(
        expected.transition,
        visit.transition,
        "visit has the correct transition"
      );
      let results = await browser.history.search({ text: expected.url });
      // all results will have the same id, so we only need to use the first one
      browser.test.assertEq(
        results[0].id,
        visit.id,
        "visit has the correct id"
      );
    }

    let details = Object.assign({}, INITIAL_DETAILS);

    await browser.history.addUrl(details);
    let results = await browser.history.getVisits({ url: details.url });

    browser.test.assertEq(
      1,
      results.length,
      "the expected number of visits were returned"
    );
    await checkVisit(results[0], details);

    details.url = `${TEST_DOMAIN}/1/`;
    await browser.history.addUrl(details);

    results = await browser.history.getVisits({ url: details.url });
    browser.test.assertEq(
      1,
      results.length,
      "the expected number of visits were returned"
    );
    await checkVisit(results[0], details);

    details.visitTime = FIRST_DATE - 1000;
    details.transition = "typed";
    await browser.history.addUrl(details);
    results = await browser.history.getVisits({ url: details.url });

    browser.test.assertEq(
      2,
      results.length,
      "the expected number of visits were returned"
    );
    await checkVisit(results[0], { ...INITIAL_DETAILS, url: details.url });
    await checkVisit(results[1], details);
    browser.test.assertEq(3, visitIds.size, "each visit has a unique visitId");
    await browser.test.notifyPass("get-visits");
  }'''))

        self.start_places()
        self.clear_history()
        extension.startup()

        extension.await_finish('get-visits')
        extension.unload()

    def test_05_transition_types(self):
        transitions = ['link', 'typed', 'auto_bookmark', 'reload']
        date = int(time.time() * 1000) - 3600 * 1000
        # pages/visits to add via History.insertMany
        page_infos = [{'url': f'http://example.com/{transition}/', 'title': transition,
                       'transition': transition, 'dates': [date - 1000 * i]}
                      for i, transition in enumerate(transitions)]

        extension = self.load_extension(
            manifest={
                'permissions': ['history'],
            },
            background=JS('''function background() {
    browser.test.onMessage.addListener(async (msg, url) => {
      switch (msg) {
        case "search": {
          let results = await browser.history.search({
            text: "",
            startTime: new Date(0),
          });
          browser.test.sendMessage("search-result", results);
          break;
        }
        case "get-visits": {
          let results = await browser.history.getVisits({ url });
          browser.test.sendMessage("get-visits-result", results);
          break;
        }
      }
    });

    browser.test.sendMessage("ready");
  }'''))

        self.start_places()
        self.clear_history()
        extension.startup()
        extension.await_message('ready')

        self.insert_many(page_infos)

        extension.send_message('search')
        results = extension.await_message('search-result')
        self.is_([result['url'] for result in results], [page['url'] for page in page_infos],
                 'search returned the expected urls')
        for page in page_infos:
            extension.send_message('get-visits', page['url'])
            visits = extension.await_message('get-visits-result')
            self.is_([visit['transition'] for visit in visits], [page['transition']],
                     'getVisits returned the expected transition')

        extension.unload()

    def test_06_on_visited(self):
        single_visit_url = 'http://example.com/1/'
        date = int(time.time() * 1000) - 3600 * 1000

        # pages/visits to add via History.insertMany
        page_infos = [
            {'url': single_visit_url, 'title': f'visit to {single_visit_url}', 'dates': [date]},
            {'url': DOUBLE_VISIT_URL, 'title': f'visit to {DOUBLE_VISIT_URL}',
             'dates': [date + 1000, date + 2000]},
            {'url': single_visit_url, 'title': 'Title Changed', 'dates': [date + 2000]},
        ]

        extension = self.load_extension(
            manifest={
                'permissions': ['history'],
            },
            background=JS('''function background() {
    let onVisitedData = [];

    browser.history.onVisited.addListener(data => {
      if (data.url.includes("moz-extension")) {
        return;
      }
      onVisitedData.push(data);
      if (onVisitedData.length == 4) {
        browser.test.sendMessage("on-visited-data", onVisitedData);
      }
    });

    // Verifying onTitleChange Event along with onVisited event
    browser.history.onTitleChanged.addListener(data => {
      browser.test.sendMessage("on-title-changed-data", data);
    });

    browser.test.sendMessage("ready");
  }'''))

        self.start_places()
        self.clear_history()
        extension.startup()
        extension.await_message('ready')

        self.insert_many(page_infos)

        on_visited_data = extension.await_message('on-visited-data')
        expected = [(page_infos[0], 0, 1), (page_infos[1], 0, 1), (page_infos[1], 1, 2),
                    (page_infos[2], 0, 2)]
        for on_visited, (page, index, visit_count) in zip(on_visited_data, expected):
            self.is_({prop: on_visited[prop]
                      for prop in ('url', 'title', 'lastVisitTime', 'visitCount')},
                     {'url': page['url'], 'title': page['title'],
                      'lastVisitTime': page['dates'][index], 'visitCount': visit_count},
                     'onVisited received the expected values')

        extension.unload()

    def test_07_history_event_page(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'eventpage@history'}},
                'permissions': ['history'],
                'background': {'persistent': False},
            },
            background=JS('''function background() {
        browser.history.onVisited.addListener(() => {
          browser.test.sendMessage("onVisited");
        });
        browser.history.onVisitRemoved.addListener(() => {
          browser.test.sendMessage("onVisitRemoved");
        });
        browser.history.onTitleChanged.addListener(() => {});
        browser.test.sendMessage("ready");
      }'''))

        extension.startup()
        extension.await_message('ready')

        # test events waken background
        extension.terminate_background()
        self.start_places()

        self.insert_many([{'url': SINGLE_VISIT_URL, 'title': 'a page',
                           'dates': [int(time.time() * 1000)]}])

        extension.await_message('ready')
        extension.await_message('onVisited')

        extension.terminate_background()
        self.clear_history()
        extension.await_message('ready')
        extension.await_message('onVisitRemoved')

        extension.unload()
