"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_getViews.js.

The add-on's code is Firefox's. Left out: the check that the views share a
browsing context group, a Gecko internal, and
test_getViews_excludes_blocked_parsing_documents, which looks into Gecko's
preloaded popup. The test has two windows where Firefox's has three, so two
sidebars."""

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_browserAction
from harness import wait_for

GENERIC_CHECKER = JS(r'''function genericChecker() {
  let kind = window.location.search.slice(1) || "background";
  window.kind = kind;

  browser.test.onMessage.addListener((msg, ...args) => {
    if (msg == kind + "-check-views") {
      let counts = {
        background: 0,
        tab: 0,
        popup: 0,
        kind: 0,
        sidebar: 0,
      };
      if (kind !== "background") {
        counts.kind = browser.extension.getViews({ type: kind }).length;
      }
      let views = browser.extension.getViews();
      let background;
      for (let i = 0; i < views.length; i++) {
        let view = views[i];
        browser.test.assertTrue(view.kind in counts, "view type is valid");
        counts[view.kind]++;
        if (view.kind == "background") {
          browser.test.assertTrue(
            view === browser.extension.getBackgroundPage(),
            "background page is correct"
          );
          background = view;
        }
      }
      if (background) {
        browser.runtime.getBackgroundPage().then(view => {
          browser.test.assertEq(
            background,
            view,
            "runtime.getBackgroundPage() is correct"
          );
          browser.test.sendMessage("counts", counts);
        });
      } else {
        browser.test.sendMessage("counts", counts);
      }
    } else if (msg == kind + "-getViews-with-filter") {
      let filter = args[0];
      let count = browser.extension.getViews(filter).length;
      browser.test.sendMessage("getViews-count", count);
    } else if (msg == kind + "-open-tab") {
      let url = browser.runtime.getURL("page.html?tab");
      browser.tabs
        .create({ windowId: args[0], url })
        .then(tab => browser.test.sendMessage("opened-tab", tab.id));
    } else if (msg == kind + "-close-tab") {
      browser.tabs.query(
        {
          windowId: args[0],
        },
        tabs => {
          let tab = tabs.find(tab => tab.url.includes("page.html?tab"));
          browser.tabs.remove(tab.id, () => {
            browser.test.sendMessage("closed");
          });
        }
      );
    }
  });
  browser.test.sendMessage(kind + "-ready");
}''')

PAGE_HTML = '''
      <!DOCTYPE html>
      <html>
      <head><meta charset="utf-8"></head>
      <body>
      <script src="page.js"></script>
      </body></html>
      '''


class GetViewsTest(FirefoxTest):

    def open_tab_in(self, window_id):
        self.extension.send_message('background-open-tab', window_id)
        self.extension.await_message('tab-ready')
        return self.extension.await_message('opened-tab')

    def check_views(self, kind, tab_count, popup_count, kind_count):
        self.extension.send_message(kind + '-check-views')
        counts = self.extension.await_message('counts')
        if kind == 'sidebar':
            # We have 2 sidebars that will answer.
            self.extension.await_message('counts')
        self.is_(counts['background'], 1, 'background count correct')
        self.is_(counts['tab'], tab_count, 'tab count correct')
        self.is_(counts['popup'], popup_count, 'popup count correct')
        self.is_(counts['kind'], kind_count, 'count for type correct')
        self.is_(counts['sidebar'], 2, 'sidebar count is constant')

    def check_views_with_filter(self, filter_, expected_count):
        self.extension.send_message('background-getViews-with-filter', filter_)
        count = self.extension.await_message('getViews-count')
        self.is_(count, expected_count, f'count for {filter_} correct')

    def trigger_popup(self, window_id, callback):
        head_browserAction.open_browser_action_in(self, self.extension, window_id)
        self.extension.await_message('popup-ready')
        callback()
        head_browserAction.close_browser_action(self, self.extension)

    def test_01(self):
        head.open_new_browser_window(self)

        extension = self.extension = self.load_extension(
            use_addon_manager='temporary',  # To automatically show sidebar on load.
            manifest={
                'permissions': ['tabs'],

                'browser_action': {
                    'default_popup': 'page.html?popup',
                    'default_area': 'navbar',
                },

                'sidebar_action': {
                    'default_panel': 'page.html?sidebar',
                },
            },
            files={
                'page.html': PAGE_HTML,
                'page.js': GENERIC_CHECKER,
            },
            background=GENERIC_CHECKER)

        extension.startup()
        extension.await_message('background-ready')

        extension.await_message('sidebar-ready')
        extension.await_message('sidebar-ready')

        background = self.browser.extension_background(extension.id)
        win_id1, win_id2 = background.eval(
            'browser.windows.getAll().then(all => all.map(({id}) => id))')
        background.close()

        self.check_views('background', 0, 0, 0)
        self.check_views('sidebar', 0, 0, 2)
        self.check_views_with_filter({'windowId': -1}, 1)
        self.check_views_with_filter({'windowId': 0}, 0)
        self.check_views_with_filter({'tabId': -1}, 3)
        self.check_views_with_filter({'tabId': 0}, 0)

        tab_id1 = self.open_tab_in(win_id1)

        self.check_views('background', 1, 0, 0)
        self.check_views('sidebar', 1, 0, 2)
        self.check_views('tab', 1, 0, 1)
        self.check_views_with_filter({'windowId': win_id1}, 2)
        self.check_views_with_filter({'tabId': tab_id1}, 1)

        tab_id2 = self.open_tab_in(win_id2)

        self.check_views('background', 2, 0, 0)
        self.check_views('sidebar', 2, 0, 2)
        self.check_views_with_filter({'windowId': win_id2}, 2)
        self.check_views_with_filter({'tabId': tab_id2}, 1)

        for win_id in (win_id1, win_id2):
            def with_popup():
                self.check_views('background', 2, 1, 0)
                self.check_views('sidebar', 2, 1, 2)
                self.check_views('popup', 2, 1, 1)
                self.check_views_with_filter({'windowId': win_id}, 3)
                self.check_views_with_filter({'type': 'popup', 'tabId': -1}, 1)

            self.trigger_popup(win_id, with_popup)

        # checking counts after popups
        self.check_views('background', 2, 0, 0)
        self.check_views('sidebar', 2, 0, 2)
        self.check_views_with_filter({'windowId': win_id1}, 2)
        self.check_views_with_filter({'tabId': -1}, 3)

        # closing one tab
        url = f'chrome-extension://{extension.id}/page.html?tab'

        def tab_count():
            return sum(target['url'] == url for target in self.browser.targets())

        extension.send_message('background-close-tab', win_id1)
        extension.await_message('closed')
        wait_for(lambda: tab_count() == 1, what='the tab to unload')

        # one tab closed, one remains
        self.check_views('background', 1, 0, 0)
        self.check_views('sidebar', 1, 0, 2)

        for win_id in (win_id1, win_id2):
            def with_popup():
                self.check_views('background', 1, 1, 0)
                self.check_views('sidebar', 1, 1, 2)
                self.check_views('tab', 1, 1, 1)
                self.check_views('popup', 1, 1, 1)

            self.trigger_popup(win_id, with_popup)

        self.check_views('sidebar', 1, 0, 2)

        extension.unload()
