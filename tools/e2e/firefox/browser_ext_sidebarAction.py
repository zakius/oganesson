"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sidebarAction.js.

Firefox's sidebar is the side panel: it is visible when a side panel shows
(head.sidebar_is_open()), SidebarController.show() is head.show_sidebar(),
hide() a click on the side panel's close button (head.hide_sidebar()), and the
icon of the sidebar's button and menu item is the icon in the side panel's
header (head.sidebar_state()). Firefox reads the icon's URL; the port gives
each image file a colour of its own (IMAGES) and reads which one shows.
AddonManager's reload() is the add-on disabled and enabled again.

Firefox opens a sidebar when its add-on installs; this browser doesn't, so
that test_01_sidebar_initial_install fails (zakius/oganesson#103). In the
other tasks, head.show_sidebar() opens the sidebar. The add-on's code is
Firefox's, as it is, and it gets the file 1.png that its icon task names:
Firefox keeps the icon's URL without reading it.

Left out: testShortcuts, the shortcuts in the menu of Firefox's sidebar
(_execute_sidebar_action is zakius/oganesson#86);
sidebar_action_hidpi_icon, a pref that changes the screen's scale while the
browser runs; and sidebar_switcher_label_bug1905771_regression_test, Gecko's
DOM.
"""

from firefox import head
from extension_test_utils import JS, FirefoxTest
from harness import wait_for
from test_importer import png

IMAGES = {
    'icon.png': (255, 0, 0),
    'icon@2x.png': (0, 0, 160),
    'updated-icon.png': (192, 96, 0),
    '1.png': (0, 128, 0),
}

FILES = {
    'sidebar.html': '''
      <!DOCTYPE html>
      <html>
      <head><meta charset="utf-8"/>
      <script src="sidebar.js"></script>
      </head>
      <body>
      A Test Sidebar
      </body></html>
    ''',
    'sidebar.js': JS('''function () {
      window.onload = () => {
        browser.test.sendMessage("sidebar");
      };
    }'''),
    **{name: png(colour) for name, colour in IMAGES.items()},
}

BACKGROUND = JS('''function () {
    browser.test.onMessage.addListener(async ({ msg, data }) => {
      if (msg === "set-panel") {
        await browser.sidebarAction.setPanel({ panel: null });
        browser.test.assertEq(
          await browser.sidebarAction.getPanel({}),
          browser.runtime.getURL("sidebar.html"),
          "Global panel can be reverted to the default."
        );
      } else if (msg === "isOpen") {
        let { arg = {}, result } = data;
        let isOpen = await browser.sidebarAction.isOpen(arg);
        browser.test.assertEq(result, isOpen, "expected value from isOpen");
      } else if (msg === "set-icon") {
        await browser.sidebarAction.setIcon({ path: data });
      }
      browser.test.sendMessage("done");
    });
  }''')


class SidebarActionTest(FirefoxTest):

    def load(self, **sidebar_action):
        return self.load_extension(
            manifest={
                'sidebar_action': {
                    'default_icon': {
                        '16': 'icon.png',
                        '32': 'icon@2x.png',
                    },
                    'default_panel': 'sidebar.html',
                    **sidebar_action,
                },
            },
            files=FILES, background=BACKGROUND)

    def show(self, extension):
        """The add-on's sidebar opens, and its page loads."""
        head.show_sidebar(self, extension)
        extension.await_message('sidebar')

    def send_message(self, extension, msg, data=None):
        extension.send_message({'msg': msg, **({} if data is None else {'data': data})})
        extension.await_message('done')

    def is_open(self, extension, result, **arg):
        self.send_message(extension, 'isOpen', {'arg': arg, 'result': result})

    def check_icon(self, name, message):
        """The side panel's header shows the image file `name`."""
        found = {}

        def shown():
            found['icon'] = head.sidebar_state(self, IMAGES)['icon']
            return found['icon'] == name
        try:
            wait_for(shown, timeout=5, interval=0.2, what='the icon')
        except AssertionError:
            pass
        self.is_(found['icon'], name, message)

    def test_01_sidebar_initial_install(self):
        self.check(not head.sidebar_is_open(self), 'sidebar box is not visible')
        manifest = {'browser_specific_settings': {'gecko': {'id': '@sidebar'}},
                    'sidebar_action': {'default_panel': 'sidebar.html'}}
        extension = self.load_extension(manifest={**manifest, 'version': '1.0'}, files=FILES,
                                        background=BACKGROUND)
        extension.startup()
        extension.await_message('sidebar', timeout=5)

        # Test sidebar is opened on install
        self.check(head.sidebar_is_open(self), 'sidebar box is visible')

        updated = self.load_extension(manifest={**manifest, 'version': '1.1'}, files=FILES,
                                      background=BACKGROUND)
        updated.startup()
        updated.await_message('sidebar', timeout=5)

        # Test sidebar is still opened after update.
        self.check(head.sidebar_is_open(self), 'sidebar still visible')
        updated.unload()

        extension.unload()
        # Test that the sidebar was closed on unload.
        self.check(not head.sidebar_is_open(self), 'sidebar box is not visible')

    def test_02_sidebar__install_closed(self):
        self.check(not head.sidebar_is_open(self), 'sidebar box is not visible')
        extension = self.load(open_at_install=False)
        extension.startup()

        # Test sidebar panel is closed on install
        self.check(not head.sidebar_is_open(self), 'sidebar box is hidden')

        self.show(extension)
        self.check(head.sidebar_is_open(self), 'Opened by the user.')

        head.hide_sidebar(self)

        # Reloading to verify the sidebar panel stays closed.
        head.set_enabled(self, extension, False)
        head.set_enabled(self, extension, True)
        self.browser.extension_background(extension.id).close()

        self.check(not head.sidebar_is_open(self), 'Hidden after reload.')

        extension.unload()

    def test_03_sidebar_two_sidebar_addons(self):
        extension2 = self.load()
        extension2.startup()
        self.show(extension2)
        self.check(head.sidebar_is_open(self), 'sidebar box is visible')

        # Test the second sidebar takes the first one's place
        extension3 = self.load()
        extension3.startup()
        self.show(extension3)
        self.check(head.sidebar_is_open(self), 'sidebar box is visible')
        extension3.unload()

        # We just close the sidebar on uninstall of the current sidebar.
        wait_for(lambda: not head.sidebar_is_open(self), what='the sidebar to close')

        extension2.unload()

    def test_04_sidebar_empty_panel(self):
        extension = self.load()
        extension.startup()
        self.show(extension)
        self.check(head.sidebar_is_open(self), 'sidebar box is visible in first window')
        self.send_message(extension, 'set-panel')
        extension.unload()

    def test_05_sidebar_isOpen(self):
        # Load extension1
        extension1 = self.load()
        extension1.startup()
        self.show(extension1)
        self.is_open(extension1, True)

        # Load extension2
        extension2 = self.load()
        extension2.startup()
        self.show(extension2)
        self.is_open(extension1, False)
        self.is_open(extension2, True)

        # Switch back to extension1's sidebar
        self.show(extension1)
        self.is_open(extension1, True)
        self.is_open(extension2, False)

        # Test passing a windowId parameter
        background = self.browser.extension_background(extension1.id)
        try:
            window_id = background.eval('browser.windows.getLastFocused().then(({id}) => id)')
        finally:
            background.close()
        window_id_current = -2
        self.is_open(extension1, True, windowId=window_id)
        self.is_open(extension2, False, windowId=window_id)
        self.is_open(extension1, True, windowId=window_id_current)
        self.is_open(extension2, False, windowId=window_id_current)

        # Open a new window
        new_window = head.open_new_browser_window(self)

        # The new window has no sidebar
        self.is_open(extension1, False)
        self.is_open(extension2, False)

        # But the original window still does
        self.is_open(extension1, True, windowId=window_id)
        self.is_open(extension2, False, windowId=window_id)

        # Close the new window
        head.close_window(self, new_window)

        # Close the sidebar in the original window
        head.hide_sidebar(self)
        self.is_open(extension1, False)
        self.is_open(extension2, False)

        extension1.unload()
        extension2.unload()

    def test_06_sidebar_action_icon_update(self):
        extension = self.load()
        extension.startup()
        self.show(extension)
        self.is_open(extension, True)
        self.check_icon('icon.png', 'Extension has the correct icon.')

        head.hide_sidebar(self)
        self.is_open(extension, False)

        self.send_message(extension, 'set-icon', '1.png')
        self.show(extension)
        self.is_open(extension, True)
        self.check_icon('1.png', 'Extension has updated icon.')

        extension.unload()
