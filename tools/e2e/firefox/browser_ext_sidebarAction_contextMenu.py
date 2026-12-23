"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sidebarAction_contextMenu.js.

Firefox's sidebar opens as the add-on installs; here head.show_sidebar() opens
it, and head.open_context_menu_in_sidebar() right-clicks in its page. The
port finds Firefox's own menu items by this browser's names for them. The
add-on's code is Firefox's, as it is.

Left out: the hidden state of Firefox's separators, and of "Inspect", which
this browser shows in an add-on's pages with developer mode on, as the tests
have it.
"""

from firefox import head
from extension_test_utils import JS


class SidebarActionContextMenuTest(head.ContextMenuTest):

    def load(self):
        """The add-on, with its sidebar open; its sidebar's page."""
        extension = self.load_extension(
            manifest={
                'permissions': ['contextMenus'],
                'sidebar_action': {
                    'default_panel': 'sidebar.html',
                },
            },
            files={
                'sidebar.html': '''
      <!DOCTYPE html>
      <html>
      <head><meta charset="utf-8"/>
      <script src="sidebar.js"></script>
      </head>
      <body>
      <span id="text">A Test Sidebar</span>
      <img id="testimg" src="data:image/svg+xml,<svg></svg>" height="10" width="10">
      </body></html>
    ''',
                'sidebar.js': JS('''function () {
      window.onload = () => {
        browser.test.sendMessage("sidebar");
      };
    }'''),
            },
            background=JS('''function () {
    browser.contextMenus.create(
      {
        id: "clickme-page",
        title: "Click me!",
        contexts: ["all"],
        onclick(info, tab) {
          browser.test.sendMessage("menu-click", tab);
        },
      },
      () => browser.test.sendMessage("menus-created")
    );
  }'''))
        extension.startup()
        extension.await_message('menus-created')
        head.show_sidebar(self, extension)
        extension.await_message('sidebar')
        return extension, self.browser.page(f'chrome-extension://{extension.id}/sidebar.html')

    def test_01_sidebar_contextmenu(self):
        extension, sidebar = self.load()

        menu = head.open_context_menu_in_sidebar(self, sidebar)
        item = menu.by_label('Click me!')
        self.assertEqual(len(item), 1, 'contextMenu item for page was found')

        head.close_extension_context_menu(self, item[0])
        tab = extension.await_message('menu-click')
        self.is_(tab, None, 'tab argument is optional, and missing in clicks from sidebars')

        extension.unload()

    def test_02_sidebar_contextmenu_hidden_items(self):
        extension, sidebar = self.load()

        menu = head.open_context_menu_in_sidebar(self, sidebar, '#text')
        for name in ('Back', 'Forward', 'Reload', 'Bookmark this tab…'):
            self.check(not menu.by_label(name), f'{name} is hidden')
        self.check(bool(menu.by_label('View page source')), 'View page source is not hidden')
        head.close_context_menu(self)

        extension.unload()

    def test_03_sidebar_image_contextmenu(self):
        extension, sidebar = self.load()

        menu = head.open_context_menu_in_sidebar(self, sidebar, '#testimg')
        self.check(bool(menu.by_label('Copy image')), 'Copy image is not hidden')
        head.close_context_menu(self)

        extension.unload()
