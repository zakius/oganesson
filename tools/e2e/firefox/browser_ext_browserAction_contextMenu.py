"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_browserAction_contextMenu.js.

The add-ons' code is Firefox's, as it is. The popup's tests are the page
action's (browser_ext_pageAction_contextMenu), with the same items and the same
reasons for those it leaves out. The menus are opened with real right clicks:
in the popup, on the add-on's toolbar button, and with the More options button
of its row in the Extensions menu (Firefox's add-ons panel). Firefox's items
are here:

- Manage Extension: Manage extension, which opens the add-on's page in
  chrome://extensions, where Firefox opens its details in about:addons.
- Remove Extension: Remove from oganesson, with a prompt.
- Pin to Toolbar, a checkbox: Unpin in the menu of the toolbar button, which
  stands for the checked one. The Extensions menu has a Pin button in the
  add-on's row instead of an item in the row's menu.

Left out: customize mode, a mode of Firefox's toolbar; Report Extension, which
sends a report to addons.mozilla.org and which this browser doesn't have; the
context menu of Firefox's own buttons (its home button, in the toolbar and the
overflow menu), whose items to move or remove a button aren't an add-on's; and
the separator after the items.
"""

from extension_test_utils import JS
from firefox import head, head_browserAction
from firefox.browser_ext_pageAction_contextMenu import (CONTEXT_MENU_ITEMS, NOT_CHECKED,
                                                        items_by_id)
from harness import Page, wait_for

EXT_DATA = {
    'manifest': {
        'permissions': ['contextMenus'],
        'browser_action': {
            'default_popup': 'popup.html',
            'default_area': 'navbar',
        },
    },
    'use_addon_manager': 'temporary',

    'files': {
        'popup.html': '''
      <!DOCTYPE html>
      <html>
      <head><meta charset="utf-8"/>
      </head>
      <body>
      <span id="text">A Test Popup</span>
      <img id="testimg" src="data:image/svg+xml,<svg></svg>" height="10" width="10">
      </body></html>
    ''',
    },

    'background': JS('''function () {
    browser.contextMenus.create(
      {
        id: "clickme-page",
        title: "Click me!",
        contexts: ["all"],
      },
      () => browser.test.sendMessage("menus-created")
    );
  }'''),
}

ID = 'addon_id@example.com'


class BrowserActionContextMenuTest(head.ContextMenuTest):

    def open_popup(self):
        extension = self.load_extension(**EXT_DATA)
        extension.startup()
        extension.await_message('menus-created')
        return extension, head_browserAction.open_browser_action_panel(self, extension, pinned=True)

    def close_popup(self, extension):
        head.close_context_menu(self)
        head_browserAction.close_browser_action(self, extension)
        extension.unload()

    def test_01_browseraction_popup_contextmenu(self):
        extension, popup = self.open_popup()

        content_area_context_menu = head.open_context_menu_in_sidebar(self, popup)
        item = content_area_context_menu.by_label('Click me!')
        self.is_(len(item), 1, 'contextMenu item for page was found')

        self.close_popup(extension)

    def test_02_browseraction_popup_contextmenu_hidden_items(self):
        extension, popup = self.open_popup()

        head.open_context_menu_in_sidebar(self, popup, '#text')
        # The menu again, with its groups of items between separators.
        content_area_context_menu = head.first_menu(self)

        for item_id, state in CONTEXT_MENU_ITEMS.items():
            if item_id not in NOT_CHECKED:
                self.is_(state, 'hidden', f'{item_id} is an item that Firefox hides')
                self.check(not items_by_id(content_area_context_menu, item_id),
                           f'{item_id} is {state}')

        self.close_popup(extension)

    def test_03_browseraction_popup_image_contextmenu(self):
        extension, popup = self.open_popup()

        content_area_context_menu = head.open_context_menu_in_sidebar(self, popup, '#testimg')

        item = content_area_context_menu.by_label('Copy image address')
        self.check(bool(item), 'context-copyimage is not hidden')
        self.check(bool(item) and item[0]['Enabled'] == 'true', 'context-copyimage is not disabled')

        self.close_popup(extension)

    def open_toolbar_context_menu(self):
        return head.open_chrome_context_menu(self, head.action_button(self))

    def item(self, menu, label):
        items = menu.by_label(label)
        self.assertEqual(len(items), 1, f'{label} should be visible')
        return items[0]

    def test_04_browseraction_contextmenu_manage_extension(self):
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {
                    'gecko': {'id': ID},
                },
                'browser_action': {
                    'default_area': 'navbar',
                },
                'options_ui': {
                    'page': 'options.html',
                },
            },
            use_addon_manager='temporary',
            files={
                'options.html': '<script src="options.js"></script>',
                'options.js': 'browser.test.sendMessage("options-loaded");',
            })
        extension.startup()
        # chrome://extensions takes the place of an empty tab, which would be
        # the only one, and closing the last tab closes the browser.
        self.open_tab('about:blank')

        menu = self.open_toolbar_context_menu()
        self.item(menu, 'Remove from oganesson')

        # Choosing 'Manage Extension' should load options
        head.close_extension_context_menu(self, self.item(menu, 'Manage extension'))
        # Check the UI to make sure that the correct view is loaded.
        url = f'chrome://extensions/?id={extension.id}'
        manager = wait_for(lambda: next((t for t in self.browser.targets()
                                         if t['url'] == url), None),
                           what="the add-on's page in chrome://extensions")
        # The page does not show the inline options browser, so we should not
        # receive an "options-loaded" event. (if we do, the test will fail due
        # to the unexpected message).
        page = Page(manager)
        page.wait_loaded(url)
        self.browser.close_target(page)

        extension.unload()

    def is_installed(self, extension):
        page = self.open_tab('chrome://extensions')
        try:
            return page.eval('chrome.management.getAll().then(all => all.some('
                             f'extension => extension.id == "{extension.id}"))')
        finally:
            self.browser.close_target(page)

    def test_05_browseraction_contextmenu_remove_extension(self):
        name = 'Awesome Add-on'
        extension = self.load_extension(
            manifest={
                'name': name,
                'browser_specific_settings': {
                    'gecko': {'id': ID},
                },
                'browser_action': {
                    'default_area': 'navbar',
                },
            },
            use_addon_manager='temporary')

        def choose_remove(menu):
            """Choosing 'Remove Extension' should show confirm dialog"""
            head.close_extension_context_menu(self, self.item(menu, 'Remove from oganesson'))
            self.browser.wait_view('Label', Text=f'Remove "{name}"?')
            self.browser.wait_view('MdTextButton', Text='Remove')

        def answer(button):
            """The dialog ignores a click in its first moments."""
            def closed():
                shown = [view for view in self.browser.views('MdTextButton', Text=button)
                         if view.visible]
                if shown:
                    self.browser.click_view(shown[0])
                return not shown
            wait_for(closed, interval=0.5, what='the dialog to close')

        extension.startup()

        # Test toolbar context menu in browserAction
        choose_remove(self.open_toolbar_context_menu())
        answer('Cancel')

        # Pin the browserAction to the addons panel
        head.pin_to_toolbar(self, extension, False)

        # Test browserAction in addons panel
        head.open_extensions_panel(self)
        choose_remove(head.open_unified_extensions_context_menu(self, name))
        answer('Cancel')
        head.close_extensions_panel(self)

        # Restore initial state
        head.pin_to_toolbar(self, extension, True)

        self.assertTrue(self.is_installed(extension), 'Addon is still installed')

        choose_remove(self.open_toolbar_context_menu())
        answer('Remove')

        wait_for(lambda: not self.is_installed(extension), what='the add-on to be uninstalled')
        # The user has removed it: there is nothing left to unload.
        self.extensions.remove(extension)
        self.unloaded.append(extension)

    def in_toolbar(self):
        # An unpinned button stays a visible view, past the window's edge.
        page = self.browser.wait_view('ContentsWebView').bounds
        return any(view.visible and view.bounds['x'] < page['x'] + page['width'] for view in
                   self.browser.views('ToolbarActionView', TooltipText='Generated extension'))

    # Tests that if Unified Extensions is enabled, that browser actions can
    # be unpinned from the toolbar to the addons panel and back again, via
    # a context menu item.
    def test_06_unified_extensions_toolbar_pinning(self):
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {
                    'gecko': {'id': ID},
                },
                'browser_action': {
                    'default_area': 'navbar',
                },
            },
            use_addon_manager='temporary')
        extension.startup()

        # Should start placed in the nav-bar.
        wait_for(self.in_toolbar, what="the add-on's button in the toolbar")

        menu = self.open_toolbar_context_menu()

        # Pinning addon to the addons panel.
        head.close_extension_context_menu(self, self.item(menu, 'Unpin'))

        wait_for(lambda: not self.in_toolbar(), what='the button to leave the toolbar')

        # Testing unpinning in the addons panel
        head.open_extensions_panel(self)
        self.browser.click_view(self.browser.wait_view('HoverButton', TooltipText='Pin'))
        head.close_extensions_panel(self)

        wait_for(self.in_toolbar, what='the button to be back in the toolbar')

        extension.unload()

    # Tests that there's no Pin to Toolbar option for unified-extensions-item's
    # in the add-ons panel, since these do not represent browser action buttons.
    def test_07_unified_extensions_item_no_pinning(self):
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {
                    'gecko': {'id': ID},
                },
            },
            use_addon_manager='temporary')
        extension.startup()

        head.open_extensions_panel(self)
        menu = head.open_unified_extensions_context_menu(self)
        for label in ('Pin', 'Unpin'):
            self.is_(menu.by_label(label), [], 'Pin to Toolbar is hidden.')
        head.close_context_menu(self)
        head.close_extensions_panel(self)

        extension.unload()
