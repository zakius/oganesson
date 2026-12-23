"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_webNavigation_bookmark_transitions.js.

The add-ons' code is Firefox's, as it is. PlacesUtils.bookmarks.insert() is
the bookmark manager's own chrome.bookmarks.create(), and each bookmark goes
again after its task. Firefox's Library, a window of its own, is the bookmark
manager, chrome://bookmarks: a double click on a bookmark there opens it in a
new tab, where Firefox's opens it in the browser window's tab. Firefox's item
"Open All in Tabs" of a folder is "Open all (3)" here."""

from extension_test_utils import JS
from firefox import head, head_webNavigation
from firefox.browser_ext_contextMenus import find
from harness import wait_for

# The bookmark bar's folder, and "Other bookmarks", Firefox's unfiled ones.
TOOLBAR = '1'
UNFILED = '2'


class WebNavigationBookmarkTransitionsTest(head_webNavigation.MochitestTest):

    def setUp(self):
        super().setUp()
        head.toggle_bookmarks_toolbar(self, True)

    def start(self, background):
        extension = self.load_extension(
            background=background,
            manifest={
                'permissions': ['webNavigation'],
            })
        extension.startup()
        extension.await_message('ready')
        return extension

    def toolbar_node(self, title, cls='BookmarkButton'):
        """getToolbarNodeForItemGuid(): the button of the bookmark called
        `title` in the bookmark bar."""
        return self.browser.wait_view(cls, Text=title)

    def wait_for_tab(self, url):
        """BrowserTestUtils.waitForNewTab(): the tab at `url`, loaded."""
        tab = self.browser.page(url)
        tab.wait_loaded(url)
        return tab

    def test_01_webnavigation_bookmark_toolbar_click_transition(self):
        test_url = 'https://example.com/?q=bookmark_toolbar'
        head_webNavigation.add_bookmark(self, TOOLBAR, 'Test Bookmark', test_url)

        extension = self.start(JS('''function backgroundScript() {
    browser.webNavigation.onCommitted.addListener(msg => {
      if (!msg.url.includes("bookmark_toolbar")) {
        return;
      }

      browser.test.assertEq(
        "https://example.com/?q=bookmark_toolbar",
        msg.url,
        "Got the expected url"
      );

      browser.test.assertEq(
        "auto_bookmark",
        msg.transitionType,
        "Got the expected auto_bookmark transitionType"
      );

      browser.test.notifyPass("webNavigation.bookmark_click.auto_bookmark");
    });

    browser.test.sendMessage("ready");
  }'''))

        # Ensure that the tab where the navigation happens has fully loaded
        tab = self.open_tab('about:blank')

        self.browser.click_view(self.toolbar_node('Test Bookmark'))

        tab.wait_loaded(test_url)
        extension.await_finish('webNavigation.bookmark_click.auto_bookmark')

        self.browser.close_target(tab)
        extension.unload()

    def test_02_webnavigation_bookmark_library_click_transition(self):
        test_url = 'https://example.com/?q=bookmark_library'
        head_webNavigation.add_bookmark(self, UNFILED, 'Test Bookmark Library', test_url)

        library = self.open_tab(f'chrome://bookmarks/?id={UNFILED}')

        extension = self.start(JS('''function backgroundScript() {
    browser.webNavigation.onCommitted.addListener(msg => {
      if (!msg.url.includes("bookmark_library")) {
        return;
      }

      browser.test.assertEq(
        "https://example.com/?q=bookmark_library",
        msg.url,
        "Got the expected url"
      );

      browser.test.assertEq(
        "auto_bookmark",
        msg.transitionType,
        "Got the expected auto_bookmark transitionType"
      );

      browser.test.notifyPass("webNavigation.library_bookmark.auto_bookmark");
    });

    browser.test.sendMessage("ready");
  }'''))

        node = find('el => el.tagName == "BOOKMARKS-ITEM" '
                    '&& el.item_?.title == "Test Bookmark Library"')
        wait_for(lambda: library.eval(f'!!{node}'), what='the bookmark in the library')
        x, y = library.eval(f'(() => {{ const r = {node}.getBoundingClientRect(); '
                            'return [r.x + r.width / 2, r.y + r.height / 2]; })()')
        for count in (1, 2):
            for kind in ('mousePressed', 'mouseReleased'):
                library.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, button='left',
                             clickCount=count)

        tab = self.wait_for_tab(test_url)
        extension.await_finish('webNavigation.library_bookmark.auto_bookmark')

        self.browser.close_target(tab)
        self.browser.close_target(library)
        extension.unload()

    def test_03_webnavigation_bookmark_toolbar_new_tab_transition(self):
        test_url = 'https://example.com/?q=bookmark_new_tab'
        head_webNavigation.add_bookmark(self, TOOLBAR, 'Test Bookmark New Tab', test_url)

        extension = self.start(JS('''function backgroundScript() {
      browser.webNavigation.onCommitted.addListener(msg => {
        if (!msg.url.includes("bookmark_new_tab")) {
          return;
        }

        browser.test.assertEq(
          "https://example.com/?q=bookmark_new_tab",
          msg.url,
          "Got the expected url"
        );

        browser.test.assertEq(
          "auto_bookmark",
          msg.transitionType,
          "Got the expected auto_bookmark transitionType for new tab"
        );

        browser.test.notifyPass("webNavigation.bookmark_new_tab.auto_bookmark");
      });

      browser.test.sendMessage("ready");
    }'''))

        self.browser.click_view(self.toolbar_node('Test Bookmark New Tab'), button=2)

        new_tab = self.wait_for_tab(test_url)
        extension.await_finish('webNavigation.bookmark_new_tab.auto_bookmark')

        self.browser.close_target(new_tab)
        extension.unload()

    def test_04_webnavigation_open_all_in_tabs_transition(self):
        test_urls = [f'https://example.com/?q=folder_bookmark_{number}' for number in (1, 2, 3)]

        folder = head_webNavigation.add_bookmark(self, TOOLBAR, 'Test Folder')
        for number, url in enumerate(test_urls, 1):
            head_webNavigation.add_bookmark(self, folder, f'Folder Bookmark {number}', url)

        extension = self.start(JS('''function backgroundScript() {
    let checkedCount = 0;

    browser.webNavigation.onCommitted.addListener(msg => {
      if (!msg.url.includes("folder_bookmark_")) {
        return;
      }

      browser.test.assertEq(
        "auto_bookmark",
        msg.transitionType,
        `Got auto_bookmark transitionType for ${msg.url}`
      );

      checkedCount++;
      if (checkedCount === 3) {
        browser.test.notifyPass("webNavigation.open_all_in_tabs.auto_bookmark");
      }
    });

    browser.test.sendMessage("ready");
  }'''))

        folder_node = self.toolbar_node('Test Folder', 'BookmarkFolderButton')

        menu = head.open_chrome_context_menu(self, folder_node)
        open_all_in_tabs, = menu.by_label('Open all (3)')
        head.close_extension_context_menu(self, open_all_in_tabs)

        tabs = [self.wait_for_tab(url) for url in test_urls]

        extension.await_finish('webNavigation.open_all_in_tabs.auto_bookmark')

        for tab in tabs:
            self.browser.close_target(tab)

        extension.unload()

    def test_05_reload_not_affected_by_bookmark_opened_in_new_tab(self):
        test_url = 'https://example.com/?q=reload_test'
        bookmark_url = 'https://example.com/?q=bookmark_other_tab'
        head_webNavigation.add_bookmark(self, TOOLBAR, 'Test Bookmark Other Tab', bookmark_url)

        extension = self.start(JS('''function backgroundScript() {
      browser.webNavigation.onCommitted.addListener(msg => {
        if (msg.url.includes("reload_test")) {
          browser.test.sendMessage("reload_transition", msg.transitionType);
        } else if (msg.url.includes("bookmark_other_tab")) {
          browser.test.assertEq(
            "auto_bookmark",
            msg.transitionType,
            "Bookmark opened in new tab should have auto_bookmark transition"
          );
          browser.test.sendMessage("bookmark_navigation_received");
        }
      });

      browser.test.sendMessage("ready");
    }'''))

        # Load a non-bookmark URL in a new tab
        initial_tab = self.open_tab(test_url)
        extension.await_message('reload_transition')

        # Open bookmark in a new tab
        self.browser.click_view(self.toolbar_node('Test Bookmark Other Tab'), button=2)

        new_tab = self.wait_for_tab(bookmark_url)
        extension.await_message('bookmark_navigation_received')

        # Go back to the original tab and reload
        self.browser.browser_call('Target.activateTarget', targetId=initial_tab.id)
        initial_tab.call('Page.reload')

        # Make sure that the reload transition is "reload", not "auto_bookmark"
        reload_transition = extension.await_message('reload_transition')
        self.is_(reload_transition, 'reload',
                 "Reload should have 'reload' transition, not 'auto_bookmark'")

        self.browser.close_target(new_tab)
        self.browser.close_target(initial_tab)
        extension.unload()

    def test_06_javascript_url_bookmark_does_not_affect_reload_transition(self):
        test_url = 'https://example.com/?q=js_bookmark_test'
        head_webNavigation.add_bookmark(self, TOOLBAR, 'JS Bookmark', 'javascript:void(0)')

        extension = self.start(JS('''function backgroundScript() {
      browser.webNavigation.onCommitted.addListener(msg => {
        if (msg.url.includes("js_bookmark_test")) {
          browser.test.sendMessage("navigation_transition", msg.transitionType);
        }
      });

      browser.test.sendMessage("ready");
    }'''))

        # Load a website in a new tab
        initial_tab = self.open_tab(test_url)
        extension.await_message('navigation_transition')

        # Click the non-navigating javascript: bookmark in the toolbar
        self.browser.click_view(self.toolbar_node('JS Bookmark'))

        # Reload the current tab
        initial_tab.call('Page.reload')

        # Ensure that the reload transition is "reload", not "auto_bookmark"
        reload_transition = extension.await_message('navigation_transition')
        self.is_(reload_transition, 'reload',
                 "Reload after clicking javascript: bookmark should have 'reload' transition, "
                 "not 'auto_bookmark'")

        self.browser.close_target(initial_tab)
        extension.unload()
