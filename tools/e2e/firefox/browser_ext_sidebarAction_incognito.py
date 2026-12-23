"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sidebarAction_incognito.js.

Firefox's sidebar opens as the add-on installs; here head.show_sidebar() opens
it. getIncognitoWindow() is a private window that the user opens
(head.open_private_window()), whose IDs come from an add-on that may see it.
Firefox looks for the add-on's sidebar among the private window's; here no
side panel shows there, also when the add-on opens its sidebar while that
window is the last focused one.

The add-on's code is Firefox's, as it is. The file "test" that it names as an
icon is an image here: Firefox keeps the icon's URL without reading it, and
this browser reads the image before it looks for the tab.
"""

from firefox import head
from extension_test_utils import JS, FirefoxTest

SIDEBAR_HTML = '''
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"/>
        <script src="sidebar.js"></script>
        </head>
        <body>
          A Test Sidebar
        </body>
        </html>
      '''


class SidebarActionIncognitoTest(FirefoxTest):

    def private_window_data(self):
        """getIncognitoWindow()'s details: the IDs of the last focused, private
        window and its tab."""
        watcher = self.load_extension(incognito_override='spanning',
                                      manifest={'permissions': ['tabs']},
                                      background='')
        watcher.startup()
        page = self.browser.extension_background(watcher.id)
        try:
            tab = page.eval('browser.tabs.query({active: true, lastFocusedWindow: true})'
                            '.then(([{id, windowId, incognito}]) => ({id, windowId, incognito}))')
        finally:
            page.close()
        watcher.unload()
        self.assertTrue(tab['incognito'])
        return {'tabId': tab['id'], 'windowId': tab['windowId']}

    def test_01_sidebarAction_not_allowed(self):
        extension = self.load_extension(
            manifest={
                'sidebar_action': {
                    'default_panel': 'sidebar.html',
                },
            },
            background=JS(r'''function background() {
  browser.test.onMessage.addListener(async pbw => {
    await browser.test.assertRejects(
      browser.sidebarAction.setTitle({
        windowId: pbw.windowId,
        title: "test",
      }),
      /Invalid window ID/,
      "should not be able to set title with windowId"
    );
    await browser.test.assertRejects(
      browser.sidebarAction.setTitle({
        tabId: pbw.tabId,
        title: "test",
      }),
      /Invalid tab ID/,
      "should not be able to set title"
    );
    await browser.test.assertRejects(
      browser.sidebarAction.getTitle({
        windowId: pbw.windowId,
      }),
      /Invalid window ID/,
      "should not be able to get title with windowId"
    );
    await browser.test.assertRejects(
      browser.sidebarAction.getTitle({
        tabId: pbw.tabId,
      }),
      /Invalid tab ID/,
      "should not be able to get title with tabId"
    );

    await browser.test.assertRejects(
      browser.sidebarAction.setIcon({
        windowId: pbw.windowId,
        path: "test",
      }),
      /Invalid window ID/,
      "should not be able to set icon with windowId"
    );
    await browser.test.assertRejects(
      browser.sidebarAction.setIcon({
        tabId: pbw.tabId,
        path: "test",
      }),
      /Invalid tab ID/,
      "should not be able to set icon with tabId"
    );

    await browser.test.assertRejects(
      browser.sidebarAction.setPanel({
        windowId: pbw.windowId,
        panel: "test",
      }),
      /Invalid window ID/,
      "should not be able to set panel with windowId"
    );
    await browser.test.assertRejects(
      browser.sidebarAction.setPanel({
        tabId: pbw.tabId,
        panel: "test",
      }),
      /Invalid tab ID/,
      "should not be able to set panel with tabId"
    );
    await browser.test.assertRejects(
      browser.sidebarAction.getPanel({
        windowId: pbw.windowId,
      }),
      /Invalid window ID/,
      "should not be able to get panel with windowId"
    );
    await browser.test.assertRejects(
      browser.sidebarAction.getPanel({
        tabId: pbw.tabId,
      }),
      /Invalid tab ID/,
      "should not be able to get panel with tabId"
    );

    await browser.test.assertRejects(
      browser.sidebarAction.isOpen({
        windowId: pbw.windowId,
      }),
      /Invalid window ID/,
      "should not be able to determine openness with windowId"
    );

    browser.test.notifyPass("pass");
  });
}'''),
            files={
                'sidebar.html': SIDEBAR_HTML,
                'sidebar.js': JS('''function () {
        window.onload = () => {
          browser.test.sendMessage("sidebar");
        };
      }'''),
                'test': head.IMAGE_BUFFER,
            })

        extension.startup()
        head.show_sidebar(self, extension)
        extension.await_message('sidebar')
        self.check(head.sidebar_header(self) is not None, 'sidebar is open in non-private window')

        private_tab = head.open_private_window(self)
        private_window = head.window_of(self, private_tab)
        details = self.private_window_data()

        self.check(head.sidebar_header(self) is None, 'sidebar is not open in private window')
        background = self.browser.extension_background(extension.id)
        try:
            background.eval('browser.sidebarAction.open()')
        finally:
            background.close()
        self.check(head.sidebar_header(self) is None, 'sidebar does not open in private window')

        # Test API access to private window data.
        extension.send_message(details)
        extension.await_finish('pass')

        head.close_window(self, private_window)
        extension.unload()
