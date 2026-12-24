"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_query.js.

The add-ons' code is Firefox's, except for the two tabs of the first query:
about:robots and about:config aren't in this browser, so two pages of
mochi.test stand for them, one with about:robots' title. The width and height
are compared with the page's innerWidth and innerHeight, at the screen's own
resolution: Firefox changes it with its pref layout.css.devPixelsPerPx, which
Chromium lacks."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_tab_pages

HTML = head_tab_pages.HTML
ROBOTS_URL = 'http://mochi.test:8888/robots'
CONFIG_URL = 'http://mochi.test:8888/config'


class TabsQueryTest(FirefoxTest):
    hosts = (*head_tab_pages.HOSTS, 'test1.example.org')
    routes = {
        **head_tab_pages.ROUTES,
        '/robots': (200, HTML, b'<!DOCTYPE html><title>Gort! Klaatu barada nikto!</title>'),
        '/config': (200, HTML, b'<!DOCTYPE html><title>config</title>'),
        '/Http2Server/': (200, HTML, b'<!DOCTYPE html><title>mochitest index /Http2Server/</title>'),
    }

    def run_query(self, background, message='tabs.query', permissions=('tabs',)):
        extension = self.load_extension(
            manifest={
                'permissions': list(permissions),
            },
            background=JS(background))
        extension.startup()
        extension.await_finish(message)
        extension.unload()

    def test_01_query(self):
        head_tab_pages.blank_first_tab(self)
        tab1 = self.open_tab(ROBOTS_URL)
        tab2 = self.open_tab(CONFIG_URL)

        head_tab_pages.select_tab(tab1)

        self.run_query('''async function() {
      let tabs = await browser.tabs.query({ lastFocusedWindow: true });
      browser.test.assertEq(tabs.length, 3, "should have three tabs");

      tabs.sort((tab1, tab2) => tab1.index - tab2.index);

      browser.test.assertEq(tabs[0].url, "about:blank", "first tab blank");
      tabs.shift();

      browser.test.assertTrue(tabs[0].active, "tab 0 active");
      browser.test.assertFalse(tabs[1].active, "tab 1 inactive");

      browser.test.assertFalse(tabs[0].pinned, "tab 0 unpinned");
      browser.test.assertFalse(tabs[1].pinned, "tab 1 unpinned");

      browser.test.assertEq(tabs[0].url, "http://mochi.test:8888/robots", "tab 0 url correct");
      browser.test.assertEq(tabs[1].url, "http://mochi.test:8888/config", "tab 1 url correct");

      browser.test.assertEq(tabs[0].status, "complete", "tab 0 status correct");
      browser.test.assertEq(tabs[1].status, "complete", "tab 1 status correct");

      browser.test.assertEq(
        tabs[0].title,
        "Gort! Klaatu barada nikto!",
        "tab 0 title correct"
      );

      tabs = await browser.tabs.query({ url: "about:blank" });
      browser.test.assertEq(tabs.length, 1, "about:blank query finds one tab");
      browser.test.assertEq(tabs[0].url, "about:blank", "with the correct url");

      browser.test.notifyPass("tabs.query");
    }''')

        self.browser.close_target(tab1)
        self.browser.close_target(tab2)

        tab1 = self.open_tab('http://example.com/')
        tab2 = self.open_tab('http://example.net/')
        tab3 = self.open_tab('http://test1.example.org/Http2Server/')

        # test simple queries
        self.run_query('''function () {
      browser.tabs.query(
        {
          url: "<all_urls>",
        },
        function (tabs) {
          browser.test.assertEq(tabs.length, 3, "should have three tabs");

          tabs.sort((tab1, tab2) => tab1.index - tab2.index);

          browser.test.assertEq(
            tabs[0].url,
            "http://example.com/",
            "tab 0 url correct"
          );
          browser.test.assertEq(
            tabs[1].url,
            "http://example.net/",
            "tab 1 url correct"
          );
          browser.test.assertEq(
            tabs[2].url,
            "http://test1.example.org/Http2Server/",
            "tab 2 url correct"
          );

          browser.test.notifyPass("tabs.query");
        }
      );
    }''')

        # match pattern
        self.run_query('''function () {
      browser.tabs.query(
        {
          url: "http://*/Http2Server*",
        },
        function (tabs) {
          browser.test.assertEq(tabs.length, 1, "should have one tab");

          browser.test.assertEq(
            tabs[0].url,
            "http://test1.example.org/Http2Server/",
            "tab 0 url correct"
          );

          browser.test.notifyPass("tabs.query");
        }
      );
    }''')

        # match array of patterns
        self.run_query('''function () {
      browser.tabs.query(
        {
          url: ["http://*/Http2Server*", "http://*.com/*"],
        },
        function (tabs) {
          browser.test.assertEq(tabs.length, 2, "should have two tabs");

          tabs.sort((tab1, tab2) => tab1.index - tab2.index);

          browser.test.assertEq(
            tabs[0].url,
            "http://example.com/",
            "tab 0 url correct"
          );
          browser.test.assertEq(
            tabs[1].url,
            "http://test1.example.org/Http2Server/",
            "tab 1 url correct"
          );

          browser.test.notifyPass("tabs.query");
        }
      );
    }''')

        # match title pattern
        self.run_query('''async function() {
      let tabs = await browser.tabs.query({
        title: "mochitest index /",
      });

      browser.test.assertEq(tabs.length, 2, "should have two tabs");

      tabs.sort((tab1, tab2) => tab1.index - tab2.index);

      browser.test.assertEq(
        tabs[0].title,
        "mochitest index /",
        "tab 0 title correct"
      );
      browser.test.assertEq(
        tabs[1].title,
        "mochitest index /",
        "tab 1 title correct"
      );

      tabs = await browser.tabs.query({
        title: "?ochitest index /*",
      });

      browser.test.assertEq(tabs.length, 3, "should have three tabs");

      tabs.sort((tab1, tab2) => tab1.index - tab2.index);

      browser.test.assertEq(
        tabs[0].title,
        "mochitest index /",
        "tab 0 title correct"
      );
      browser.test.assertEq(
        tabs[1].title,
        "mochitest index /",
        "tab 1 title correct"
      );
      browser.test.assertEq(
        tabs[2].title,
        "mochitest index /Http2Server/",
        "tab 2 title correct"
      );

      browser.test.notifyPass("tabs.query");
    }''')

        # match highlighted
        self.run_query('''async function () {
      let tabs1 = await browser.tabs.query({ highlighted: false });
      browser.test.assertEq(
        3,
        tabs1.length,
        "should have three non-highlighted tabs"
      );

      let tabs2 = await browser.tabs.query({ highlighted: true });
      browser.test.assertEq(1, tabs2.length, "should have one highlighted tab");

      for (let tab of [...tabs1, ...tabs2]) {
        browser.test.assertEq(
          tab.active,
          tab.highlighted,
          "highlighted and active are equal in tab " + tab.index
        );
      }

      browser.test.notifyPass("tabs.query");
    }''')

        # test width and height
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
            },
            background=JS('''function () {
      browser.test.onMessage.addListener(async () => {
        let tabs = await browser.tabs.query({ active: true });

        browser.test.assertEq(tabs.length, 1, "should have one tab");
        browser.test.sendMessage("dims", {
          width: tabs[0].width,
          height: tabs[0].height,
        });
      });
      browser.test.sendMessage("ready");
    }'''))
        extension.startup()
        extension.await_message('ready')

        client_width, client_height = tab3.eval('[innerWidth, innerHeight]')

        extension.send_message('check-size')
        dims = extension.await_message('dims')
        self.is_(dims['width'], client_width, 'tab reports expected width')
        self.is_(dims['height'], client_height, 'tab reports expected height')

        extension.unload()

        self.browser.close_target(tab1)
        self.browser.close_target(tab2)
        self.browser.close_target(tab3)

    def test_02_testQueryPermissions(self):
        self.run_query('''async function() {
      try {
        let tabs = await browser.tabs.query({
          currentWindow: true,
          active: true,
        });
        browser.test.assertEq(tabs.length, 1, "Expect query to return tabs");
        browser.test.notifyPass("queryPermissions");
      } catch (e) {
        browser.test.notifyFail("queryPermissions");
      }
    }''', message='queryPermissions', permissions=())

    def test_03_testInvalidUrl(self):
        self.run_query('''async function() {
      await browser.test.assertRejects(
        browser.tabs.query({ url: "http://test1.net" }),
        "Invalid url pattern: http://test1.net",
        "Expected url to match pattern"
      );
      await browser.test.assertRejects(
        browser.tabs.query({ url: ["test2"] }),
        "Invalid url pattern: test2",
        "Expected an array with an invalid match pattern"
      );
      await browser.test.assertRejects(
        browser.tabs.query({ url: ["http://www.bbc.com/", "test3"] }),
        "Invalid url pattern: test3",
        "Expected an array with an invalid match pattern"
      );
      browser.test.notifyPass("testInvalidUrl");
    }''', message='testInvalidUrl')

    def test_04_query_index(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
            },
            background=JS(r'''function () {
      browser.tabs.onCreated.addListener(async function ({
        index,
        windowId,
        id,
      }) {
        browser.test.assertThrows(
          () => browser.tabs.query({ index: -1 }),
          /-1 is too small \(must be at least 0\)/,
          "tab indices must be non-negative"
        );

        let tabs = await browser.tabs.query({ index, windowId });
        browser.test.assertEq(tabs.length, 1, `Got one tab at index ${index}`);
        browser.test.assertEq(tabs[0].id, id, "The tab is the right one");

        tabs = await browser.tabs.query({ index: 1e5, windowId });
        browser.test.assertEq(tabs.length, 0, "There is no tab at this index");

        browser.test.notifyPass("tabs.query");
      });
    }'''))

        extension.startup()
        tab = self.open_tab('http://example.com/')
        extension.await_finish('tabs.query')
        self.browser.close_target(tab)
        extension.unload()

    def test_05_query_window(self):
        self.run_query('''async function () {
      let badWindowId = 0;
      for (let { id } of await browser.windows.getAll()) {
        badWindowId = Math.max(badWindowId, id + 1);
      }

      let tabs = await browser.tabs.query({ windowId: badWindowId });
      browser.test.assertEq(
        tabs.length,
        0,
        "No tabs because there is no such window ID"
      );

      let { id: currentWindowId } = await browser.windows.getCurrent();
      tabs = await browser.tabs.query({ currentWindow: true });
      browser.test.assertEq(
        tabs[0].windowId,
        currentWindowId,
        "Got tabs from the current window"
      );

      let { id: lastFocusedWindowId } = await browser.windows.getLastFocused();
      tabs = await browser.tabs.query({ lastFocusedWindow: true });
      browser.test.assertEq(
        tabs[0].windowId,
        lastFocusedWindowId,
        "Got tabs from the last focused window"
      );

      browser.test.notifyPass("tabs.query");
    }''')
