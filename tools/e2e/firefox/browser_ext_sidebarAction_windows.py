"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sidebarAction_windows.js.

The new window is one that the user opens with Ctrl+N. Firefox looks for the
image styling of the sidebar's menu item in each window, which this browser
doesn't have: the port looks for the image in the header of each window's side
panel (head.sidebar_state()), and gives the add-on, which has no icon in
Firefox's test, an icon of one colour to look for. The add-on's code is
Firefox's, as it is.
"""

from firefox import head
from extension_test_utils import JS, FirefoxTest
from harness import Page, wait_for
from test_importer import png

IMAGES = {'icon.png': (0, 128, 0)}


class SidebarActionWindowsTest(FirefoxTest):

    def check_sidebar(self, message):
        """The newest window's side panel shows, with the add-on's icon."""
        wait_for(lambda: head.sidebar_header(self), what='the sidebar')
        self.check(True, message)
        wait_for(lambda: head.sidebar_state(self, IMAGES)['icon'] == 'icon.png', interval=0.2,
                 what="the add-on's icon")

    def test_01_sidebar_windows(self):
        extension = self.load_extension(
            use_addon_manager='temporary',
            manifest={
                'icons': {'16': 'icon.png'},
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
      A Test Sidebar
      </body></html>
    ''',
                'sidebar.js': JS('''function () {
      window.onload = () => {
        browser.test.sendMessage("sidebar");
      };
    }'''),
                **{name: png(colour) for name, colour in IMAGES.items()},
            })
        extension.startup()
        # Test sidebar is opened on install
        extension.await_message('sidebar')
        self.check_sidebar('sidebar box is visible in first window')

        before = {target['id'] for target in self.browser.targets()}
        self.browser.key('ctrl+n')
        # The new window's sidebar is a page too, in no window.
        page = Page(wait_for(lambda: next((target for target in self.browser.targets()
                                           if target['id'] not in before
                                           and target['type'] == 'page'
                                           and not target['url'].startswith('chrome-extension:')),
                                          None),
                             what='the new window'))
        window = head.window_of(self, page)
        page.close()

        extension.await_message('sidebar')
        self.check_sidebar('sidebar box is visible in second window')

        extension.unload()
        head.close_window(self, window)
