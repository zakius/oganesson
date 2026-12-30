"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_menus_replace_menu_context.js.

The items are found by their labels. runtime.id is the ID in the add-ons'
URLs here, so the background tells the two add-ons apart by the Gecko IDs in
their manifests. A property that is undefined is missing from a message."""

from firefox import head
from extension_test_utils import JS

SOME_TAB = 'http://example.com/?SomeTab'
BACKGROUND = JS('''function background() {
  const HTTP_URL = "http://example.com/?SomeTab";
  browser.test.onMessage.addListener(async (msg, tabId) => {
    browser.test.assertEq(
      "testTabAccess",
      msg,
      `Expected message in ${browser.runtime.id}`
    );
    let tab = await browser.tabs.get(tabId);
    if (!tab.url) {
      // tabs or activeTab not active.
      browser.test.sendMessage("testTabAccessDone", "tab_no_url");
      return;
    }
    try {
      let [url] = await browser.tabs.executeScript(tabId, {
        code: "document.URL",
      });
      browser.test.assertEq(
        HTTP_URL,
        url,
        "Expected successful executeScript"
      );
      browser.test.sendMessage("testTabAccessDone", "executeScript_ok");
    } catch (e) {
      browser.test.assertEq(
        "Missing host permission for the tab",
        e.message,
        "Expected error message"
      );
      browser.test.sendMessage("testTabAccessDone", "executeScript_failed");
    }
  });
  browser.menus.onShown.addListener((info, tab) => {
    browser.test.assertEq(
      "tab",
      info.viewType,
      "Expected viewType at onShown"
    );
    browser.test.assertEq(
      undefined,
      info.linkUrl,
      "Expected linkUrl at onShown"
    );
    browser.test.assertEq(
      undefined,
      info.srckUrl,
      "Expected srcUrl at onShown"
    );
    browser.test.sendMessage("onShown", {
      menuIds: info.menuIds.sort(),
      contexts: info.contexts,
      bookmarkId: info.bookmarkId,
      pageUrl: info.pageUrl,
      frameUrl: info.frameUrl,
      tabId: tab && tab.id,
    });
  });
  browser.menus.onClicked.addListener((info, tab) => {
    browser.test.assertEq(
      "tab",
      info.viewType,
      "Expected viewType at onClicked"
    );
    browser.test.assertEq(
      undefined,
      info.linkUrl,
      "Expected linkUrl at onClicked"
    );
    browser.test.assertEq(
      undefined,
      info.srckUrl,
      "Expected srcUrl at onClicked"
    );
    browser.test.sendMessage("onClicked", {
      menuItemId: info.menuItemId,
      bookmarkId: info.bookmarkId,
      pageUrl: info.pageUrl,
      frameUrl: info.frameUrl,
      tabId: tab && tab.id,
    });
  });

  // Minimal properties to define menu items for a specific context.
  browser.menus.create({
    id: "tab_context",
    title: "tab_context",
    contexts: ["tab"],
  });
  browser.menus.create({
    id: "bookmark_context",
    title: "bookmark_context",
    contexts: ["bookmark"],
  });

  // documentUrlPatterns in the tab context applies to the tab's URL.
  browser.menus.create({
    id: "tab_context_http",
    title: "tab_context_http",
    contexts: ["tab"],
    documentUrlPatterns: [HTTP_URL],
  });
  browser.menus.create({
    id: "tab_context_moz_unexpected",
    title: "tab_context_moz",
    contexts: ["tab"],
    documentUrlPatterns: ["moz-extension://*/tab.html"],
  });
  // When viewTypes is present, the document's URL is matched instead.
  browser.menus.create({
    id: "tab_context_viewType_http_unexpected",
    title: "tab_context_viewType_http",
    contexts: ["tab"],
    viewTypes: ["tab"],
    documentUrlPatterns: [HTTP_URL],
  });
  browser.menus.create({
    id: "tab_context_viewType_moz",
    title: "tab_context_viewType_moz",
    contexts: ["tab"],
    viewTypes: ["tab"],
    documentUrlPatterns: ["moz-extension://*/tab.html"],
  });

  // documentUrlPatterns is not restricting bookmark menu items.
  browser.menus.create({
    id: "bookmark_context_http",
    title: "bookmark_context_http",
    contexts: ["bookmark"],
    documentUrlPatterns: [HTTP_URL],
  });
  browser.menus.create({
    id: "bookmark_context_moz",
    title: "bookmark_context_moz",
    contexts: ["bookmark"],
    documentUrlPatterns: ["moz-extension://*/tab.html"],
  });
  // When viewTypes is present, the document's URL is matched instead.
  browser.menus.create({
    id: "bookmark_context_viewType_http_unexpected",
    title: "bookmark_context_viewType_http",
    contexts: ["bookmark"],
    viewTypes: ["tab"],
    documentUrlPatterns: [HTTP_URL],
  });
  browser.menus.create({
    id: "bookmark_context_viewType_moz",
    title: "bookmark_context_viewType_moz",
    contexts: ["bookmark"],
    viewTypes: ["tab"],
    documentUrlPatterns: ["moz-extension://*/tab.html"],
  });

  browser.menus.create({ id: "link_context", title: "link_context" }, () => {
    browser.test.sendMessage("menu_items_registered");
  });

  if (browser.runtime.getManifest().browser_specific_settings.gecko.id === "@menu-test-extension") {
    browser.tabs.create({ url: "tab.html" });
  }
}''')


def labels(items):
    """getVisibleChildrenIds(), by the items' labels."""
    return [head.label_of(item) for item in items]


class MenusReplaceMenuContextTest(head.ContextMenuTest):
    hosts = ('mochi.test', 'example.com')
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>Some tab</title>')}

    def check_menu(self, menu, expected):
        """The menu has the first add-on's items `expected`, a separator and
        the other add-on's submenu, which has the same items. Returns the
        submenu, open."""
        self.assertEqual([labels(group) for group in menu.groups],
                         [expected, ['Generated extension']])
        submenu = head.open_submenu(self, menu.by_label('Generated extension')[0])
        self.assertEqual(labels(submenu.items), expected)
        return submenu

    def check_tab_access(self, extension, tab_id, expected, message):
        extension.send_message('testTabAccess', tab_id)
        self.assertEqual(extension.await_message('testTabAccessDone'), expected, message)

    def test_overrideContext_with_context(self):
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': '@menu-test-extension'}},
                'permissions': ['menus', 'menus.overrideContext', 'tabs', 'bookmarks'],
            },
            files={
                'tab.html': '''
                  <!DOCTYPE html><meta charset="utf-8">
                  <a href="http://example.com/">Link</a>
                  <script src="tab.js"></script>
                ''',
                'tab.js': JS('''async () => {
                  let [tab] = await browser.tabs.query({
                    url: "http://example.com/?SomeTab",
                  });
                  let bookmark = await browser.bookmarks.create({
                    title: "Bookmark for menu test",
                    url: "http://example.com/bookmark",
                  });
                  let testCases = [
                    {
                      context: "tab",
                      tabId: tab.id,
                    },
                    {
                      context: "tab",
                      tabId: tab.id,
                    },
                    {
                      context: "bookmark",
                      bookmarkId: bookmark.id,
                    },
                    {
                      context: "tab",
                      tabId: 123456789, // Some invalid tabId.
                    },
                  ];

                  // eslint-disable-next-line mozilla/balanced-listeners
                  document.addEventListener("contextmenu", () => {
                    browser.menus.overrideContext(testCases.shift());
                    browser.test.sendMessage("oncontextmenu_in_dom");
                  });

                  browser.test.sendMessage("setup_ready", {
                    bookmarkId: bookmark.id,
                    tabId: tab.id,
                    httpUrl: tab.url,
                    extensionUrl: document.URL,
                  });
                }'''),
            },
            background=BACKGROUND)

        tab = self.open_tab(SOME_TAB)

        other_extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': '@other-test-extension'}},
                'permissions': ['menus', 'bookmarks', 'activeTab'],
            },
            background=BACKGROUND)
        other_extension.startup()
        other_extension.await_message('menu_items_registered')

        extension.startup()
        extension.await_message('menu_items_registered')

        setup = extension.await_message('setup_ready')
        bookmark_id, tab_id, http_url, extension_url = (
            setup[name] for name in ('bookmarkId', 'tabId', 'httpUrl', 'extensionUrl'))
        self.assertEqual(extension_url, f'moz-extension://{extension.id}/tab.html')
        # The second add-on sees a different extension's real origin.
        other_view = f'chrome-extension://{extension.id}/tab.html'
        page = head.extension_tab(self, extension, 'tab.html')

        # Test case 1: context=tab
        menu = head.open_context_menu(self, page, 'a')
        extension.await_message('oncontextmenu_in_dom')
        for ext in (extension, other_extension):
            self.assertEqual(
                ext.await_message('onShown'),
                {
                    'menuIds': [
                        'tab_context',
                        'tab_context_http',
                        'tab_context_viewType_moz',
                    ],
                    'contexts': ['tab'],
                    # No pageUrl, because extension has no host permissions.
                    'frameUrl': extension_url if ext is extension else other_view,
                    'tabId': tab_id,
                },
                'Expected onShown details after changing context to tab')
        submenu = self.check_menu(
            menu, ['tab_context', 'tab_context_http', 'tab_context_viewType_moz'])

        self.check_tab_access(extension, tab_id, 'executeScript_failed',
                              'executeScript should fail due to the lack of permissions.')
        self.check_tab_access(other_extension, tab_id, 'tab_no_url',
                              'Other extension should not have activeTab permissions yet.')

        # Click on the menu item of the other extension to unlock host permissions.
        head.close_extension_context_menu(self, submenu.by_label('tab_context')[0])
        clicked = {
            'menuItemId': 'tab_context',
            'pageUrl': http_url,
            'frameUrl': extension_url,
            'tabId': tab_id,
        }
        self.assertEqual(other_extension.await_message('onClicked'), {**clicked, 'frameUrl': other_view},
                         'Expected onClicked details after changing context to tab')

        self.check_tab_access(
            extension, tab_id, 'executeScript_failed',
            'executeScript of extension that created the menu should still fail.')
        self.check_tab_access(other_extension, tab_id, 'executeScript_ok',
                              'Other extension should have activeTab permissions.')

        # Test case 2: context=tab, click on menu item of extension..
        menu = head.open_context_menu(self, page, 'a')
        extension.await_message('oncontextmenu_in_dom')
        # The previous test has already verified the visible menu items,
        # so we skip checking the onShown result and only test clicking.
        extension.await_message('onShown')
        other_extension.await_message('onShown')
        head.close_extension_context_menu(self, menu.by_label('tab_context')[0])
        self.assertEqual(extension.await_message('onClicked'), clicked,
                         'Expected onClicked details after changing context to tab')
        self.check_tab_access(
            extension, tab_id, 'executeScript_failed',
            'activeTab permission should not be available to the extension that created the menu.')

        # Test case 3: context=bookmark
        items = ['bookmark_context', 'bookmark_context_http', 'bookmark_context_moz',
                 'bookmark_context_viewType_moz']
        menu = head.open_context_menu(self, page, 'a')
        extension.await_message('oncontextmenu_in_dom')
        for ext in (extension, other_extension):
            self.assertEqual(
                ext.await_message('onShown'),
                {
                    'menuIds': items,
                    'contexts': ['bookmark'],
                    'bookmarkId': bookmark_id,
                    'frameUrl': extension_url if ext is extension else other_view,
                },
                'Expected onShown details after changing context to bookmark')
        self.check_menu(menu, items)
        head.close_context_menu(self)

        # Test case 4: context=tab, invalid tabId.
        menu = head.open_context_menu(self, page, 'a')
        extension.await_message('oncontextmenu_in_dom')
        # When an invalid tabId is used, all extension menu logic is skipped and
        # the default menu is shown.
        self.assertIn('Open link in new tab', labels(menu.items),
                      'The default menu item should be there')
        head.close_context_menu(self)

        extension.unload()
        other_extension.unload()
        self.browser.close_target(tab)
