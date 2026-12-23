"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_menus_replace_menu.js.

The add-ons' items are found by their labels, which name them. The default
item on a link is this browser's "Open link in new tab". Firefox's menu ends
with the add-ons' items, where this browser's has "Inspect" and the bundled
uBlock Origin's item too, so the port checks that another add-on's item comes
after the default ones. Firefox puts the items of an add-on that asks for
showDefaults after its row of navigation buttons on Linux and Windows, and at
the menu's top on macOS; this browser's menu has no such row, so they are at
its top. An empty menu has views' "(empty)" row (EmptyMenuMenuItem), which
isn't one of the harness's menu items. The macOS prefs are left out."""

from firefox import head
from extension_test_utils import JS

LINK_ITEM = 'Open link in new tab'
OWN_ITEMS = ['bg_1', 'bg_2', 'tab_1', 'tab_2']
OWN_ITEMS_NOLINK = ['bg_1', 'tab_1', 'tab_2']
OTHER_ITEM = 'other_extension_item'


def labels(menu):
    """getVisibleChildrenIds(), by the items' labels."""
    return [head.label_of(item) for item in menu.items]


class MenusReplaceMenuTest(head.ContextMenuTest):

    def check_defaults(self, shown, default):
        """The default item `default` is in the menu, and the other add-on's
        item after it."""
        self.assertIn(default, shown, "The default menu item should be there")
        self.assertIn(OTHER_ITEM, shown)
        self.assertGreater(shown.index(OTHER_ITEM), shown.index(default),
                           "Other extension menu item should be after the default ones.")

    def test_01_overrideContext_in_extension_tab(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['menus', 'menus.overrideContext'],
            },
            files={
                'tab.html': '''
                  <!DOCTYPE html><meta charset="utf-8">
                  <a href="http://example.com/">Link</a>
                  <p>Some text</p>
                  <div id="shadowHost"></div>
                  <script src="tab.js"></script>
                ''',
                'tab.js': JS('''function extensionTabScript() {
                  document.addEventListener(
                    "contextmenu",
                    () => {
                      browser.menus.overrideContext({});
                      browser.test.sendMessage("oncontextmenu_in_dom_part_1");
                    },
                    { once: true }
                  );

                  let shadowRoot = document
                    .getElementById("shadowHost")
                    .attachShadow({ mode: "open" });
                  shadowRoot.innerHTML = `<a href="http://example.com/">Link</a>`;
                  shadowRoot.firstChild.addEventListener(
                    "contextmenu",
                    () => {
                      browser.menus.overrideContext({});
                      browser.test.sendMessage("oncontextmenu_in_shadow_dom");
                    },
                    { once: true }
                  );

                  document.querySelector("p").addEventListener(
                    "contextmenu",
                    () => {
                      browser.menus.overrideContext({ showDefaults: true });
                    },
                    { once: true }
                  );

                  browser.menus.create({
                    id: "tab_1",
                    title: "tab_1",
                    documentUrlPatterns: [document.URL],
                    onclick() {
                      document.addEventListener(
                        "contextmenu",
                        () => {
                          // Verifies that last call takes precedence.
                          browser.menus.overrideContext({ showDefaults: false });
                          browser.menus.overrideContext({ showDefaults: true });
                          browser.test.sendMessage("oncontextmenu_in_dom_part_2");
                        },
                        { once: true }
                      );
                      browser.test.sendMessage("onClicked_tab_1");
                    },
                  });
                  browser.menus.create(
                    {
                      id: "tab_2",
                      title: "tab_2",
                      onclick() {
                        browser.test.sendMessage("onClicked_tab_2");
                      },
                    },
                    () => {
                      browser.test.sendMessage("menu-registered");
                    }
                  );
                }'''),
            },
            background=JS('''function background() {
              // Expected to match and thus be visible.
              browser.menus.create({ id: "bg_1", title: "bg_1" });
              browser.menus.create({
                id: "bg_2",
                title: "bg_2",
                targetUrlPatterns: ["*://example.com/*"],
              });

              // Expected to not match and be hidden.
              browser.menus.create({
                id: "bg_3",
                title: "bg_3",
                targetUrlPatterns: ["*://nomatch/*"],
              });
              browser.menus.create({
                id: "bg_4",
                title: "bg_4",
                documentUrlPatterns: [document.URL],
              });

              browser.menus.onShown.addListener(info => {
                browser.test.assertEq("tab", info.viewType, "Expected viewType");
                let sortedContexts = info.contexts.sort().join(",");
                if (info.contexts.includes("link")) {
                  browser.test.assertEq(
                    "bg_1,bg_2,tab_1,tab_2",
                    info.menuIds.join(","),
                    "Expected menu items."
                  );
                  browser.test.assertEq(
                    "all,link",
                    sortedContexts,
                    "Expected menu contexts"
                  );
                } else if (info.contexts.includes("page")) {
                  browser.test.assertEq(
                    "bg_1,tab_1,tab_2",
                    info.menuIds.join(","),
                    "Expected menu items."
                  );
                  browser.test.assertEq(
                    "all,page",
                    sortedContexts,
                    "Expected menu contexts"
                  );
                } else {
                  browser.test.fail(`Unexpected menu context: ${sortedContexts}`);
                }
                browser.test.sendMessage("onShown");
              });

              browser.tabs.create({ url: "tab.html" });
            }'''))

        other_extension = self.load_extension(
            manifest={
                'permissions': ['menus'],
            },
            background=JS('''function background() {
              browser.menus.create(
                { id: "other_extension_item", title: "other_extension_item" },
                () => {
                  browser.test.sendMessage("other_extension_item_created");
                }
              );
            }'''))
        other_extension.startup()
        other_extension.await_message('other_extension_item_created')

        extension.startup()
        extension.await_message('menu-registered')
        tab = head.extension_tab(self, extension, 'tab.html')

        # Tests overrideContext({})
        menu = head.open_context_menu(self, tab, 'a')
        extension.await_message('oncontextmenu_in_dom_part_1')
        extension.await_message('onShown')
        self.assertEqual(labels(menu), OWN_ITEMS, 'Expected only extension menu items')
        head.close_extension_context_menu(self, menu.by_label('tab_1')[0])
        extension.await_message('onClicked_tab_1')

        # Tests overrideContext({showDefaults:true}))
        menu = head.open_context_menu(self, tab, 'a')
        extension.await_message('oncontextmenu_in_dom_part_2')
        extension.await_message('onShown')
        shown = labels(menu)
        self.assertEqual(shown[:len(OWN_ITEMS)], OWN_ITEMS,
                         'Expected extension menu items at the start.')
        self.check_defaults(shown, LINK_ITEM)
        head.close_extension_context_menu(self, menu.by_label('tab_2')[0])
        extension.await_message('onClicked_tab_2')

        # Tests that previous overrideContext call has been forgotten,
        # so the default behavior should occur (=move items into submenu).
        menu = head.open_context_menu(self, tab, 'a')
        extension.await_message('onShown')
        shown = labels(menu)
        self.check_defaults(shown, LINK_ITEM)
        top = menu.by_label('Generated extension')
        self.assertEqual(len(top), 1, 'Expected top-level menu element for extension.')
        self.assertGreater(shown.index('Generated extension'), shown.index(LINK_ITEM),
                           'Extension menu should be after the default items.')
        submenu = head.open_submenu(self, top[0])
        self.assertEqual(labels(submenu), OWN_ITEMS,
                         'Extension menu items should be in the submenu by default.')
        head.close_context_menu(self)

        # Tests that overrideContext({}) can be used from a listener inside shadow DOM.
        menu = head.open_context_menu(self, tab, JS(
            '() => document.getElementById("shadowHost").shadowRoot.firstChild'))
        extension.await_message('oncontextmenu_in_shadow_dom')
        extension.await_message('onShown')
        self.assertEqual(
            labels(menu), OWN_ITEMS,
            'Expected only extension menu items after overrideContext({}) in shadow DOM')
        head.close_context_menu(self)

        # Tests overrideContext({showDefaults:true}) on a non-link
        menu = head.open_context_menu(self, tab, 'p')
        extension.await_message('onShown')
        shown = labels(menu)
        self.assertEqual(shown[:len(OWN_ITEMS_NOLINK)], OWN_ITEMS_NOLINK,
                         'Expected extension menu items at the start.')
        self.check_defaults(shown, 'Save as...')
        head.close_context_menu(self)

        # Unloading the extension will automatically close the extension's tab.html
        extension.unload()
        other_extension.unload()

    def test_02_overrideContext_sidebar_edge_cases(self):
        extension = self.load_extension(
            use_addon_manager='temporary',  # To automatically show sidebar on load.
            manifest={
                'permissions': ['menus', 'menus.overrideContext'],
                'sidebar_action': {
                    'default_panel': 'sidebar.html',
                },
            },
            files={
                'sidebar.html': '''
                  <!DOCTYPE html><meta charset="utf-8">
                  <a href="http://example.com/">Link</a>
                  <script src="sidebar.js"></script>
                ''',
                'sidebar.js': JS('''function sidebarJs() {
                  const TIME_BEFORE_MENU_SHOWN = Date.now();
                  let count = 0;
                  // eslint-disable-next-line mozilla/balanced-listeners
                  document.addEventListener("contextmenu", event => {
                    ++count;
                    if (count === 1) {
                      browser.menus.overrideContext({});
                    } else if (count === 2) {
                      browser.menus.overrideContext({});
                      event.preventDefault(); // Prevent menu from being shown.

                      // We are not expecting a menu. Wait for the time it took to show and
                      // hide the previous menu, to check that no new menu appears.
                      // eslint-disable-next-line mozilla/no-arbitrary-setTimeout
                      setTimeout(() => {
                        browser.test.sendMessage(
                          "stop_waiting_for_menu_shown",
                          "timer_reached"
                        );
                      }, Date.now() - TIME_BEFORE_MENU_SHOWN);
                    } else if (count === 3) {
                      // The overrideContext from the previous call should be forgotten.
                      // Use the default behavior, i.e. show the default menu.
                    } else {
                      browser.test.fail(`Unexpected menu count: ${count}`);
                    }

                    browser.test.sendMessage("oncontextmenu_in_dom");
                  });

                  browser.menus.onShown.addListener(info => {
                    browser.test.assertEq("sidebar", info.viewType, "Expected viewType");
                    if (count === 1) {
                      browser.test.assertEq("", info.menuIds.join(","), "Expected no items");
                      browser.menus.create({ id: "some_item", title: "some_item" }, () => {
                        browser.test.sendMessage("onShown_1_and_menu_item_created");
                      });
                    } else if (count === 2) {
                      browser.test.fail(
                        "onShown should not have fired when the menu is not shown."
                      );
                    } else if (count === 3) {
                      browser.test.assertEq(
                        "some_item",
                        info.menuIds.join(","),
                        "Expected menu item"
                      );
                      browser.test.sendMessage("onShown_3");
                    } else {
                      browser.test.fail(`Unexpected onShown at count: ${count}`);
                    }
                  });

                  browser.test.onMessage.addListener(async msg => {
                    browser.test.assertEq("refresh_menus", msg, "Expected message");
                    browser.test.assertEq(1, count, "Expected at first menu test");
                    await browser.menus.refresh();
                    browser.test.sendMessage("menus_refreshed");
                  });

                  browser.menus.onHidden.addListener(() => {
                    browser.test.sendMessage("onHidden", count);
                  });

                  browser.test.sendMessage("sidebar_ready");
                }'''),
            },
            background=JS('''function background() {
              browser.test.assertThrows(
                () => {
                  browser.menus.overrideContext({ someInvalidParameter: true });
                },
                /Unexpected property "someInvalidParameter"/,
                "overrideContext should be available and the parameters be validated."
              );
              browser.test.sendMessage("bg_test_done");
            }'''))
        extension.startup()
        extension.await_message('bg_test_done')
        extension.await_message('sidebar_ready')
        sidebar = self.browser.page(f'chrome-extension://{extension.id}/sidebar.html')

        # Checks that a menu can initially be empty and be updated.
        head.right_click_in_sidebar(self, sidebar, 'a')
        extension.await_message('oncontextmenu_in_dom')
        extension.await_message('onShown_1_and_menu_item_created')
        self.browser.wait_view('EmptyMenuMenuItem')
        self.assertEqual(self.browser.menus(), [], 'Expected no items, initially')
        extension.send_message('refresh_menus')
        extension.await_message('menus_refreshed')
        self.assertEqual(labels(head.first_menu(self)), ['some_item'], 'Expected updated menu')
        self.assertEqual(self.empty_rows(), [], 'the menu is no longer empty')
        head.close_context_menu(self)
        self.assertEqual(extension.await_message('onHidden'), 1, 'Menu hidden')

        # Trigger a context menu. The page has prevented the menu from being
        # shown.
        head.right_click_in_sidebar(self, sidebar, 'a')
        extension.await_message('oncontextmenu_in_dom')
        self.assertEqual(extension.await_message('stop_waiting_for_menu_shown'),
                         'timer_reached', 'The menu should not be shown.')
        self.assertEqual(self.browser.menus() + self.empty_rows(), [],
                         'The menu should not be shown.')

        # The default menu when the menu is reopened after event.preventDefault()
        menu = head.open_context_menu_in_sidebar(self, sidebar, 'a')
        extension.await_message('oncontextmenu_in_dom')
        extension.await_message('onShown_3')
        shown = labels(menu)
        self.assertIn(LINK_ITEM, shown, "The default menu item should be there")
        self.assertIn('some_item', shown, 'Expected extension menu item')
        head.close_context_menu(self)
        self.assertEqual(extension.await_message('onHidden'), 3, 'Menu hidden')

        extension.unload()

    def empty_rows(self):
        """The "(empty)" rows of the open menus."""
        return [view for view in self.browser.views('EmptyMenuMenuItem') if view.visible]
