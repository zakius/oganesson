"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sidebarAction_click.js.

The click is DevTools' input in the sidebar's page, since the side panel isn't
the tab's view. The add-on's code is Firefox's, as it is.
"""

from firefox import head
from extension_test_utils import JS, FirefoxTest


class SidebarActionClickTest(FirefoxTest):
    hosts = ('mochi.test',)
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>mochi.test</title>')}

    def test_sidebar_click_isAppTab_behavior(self):
        extension = self.load_extension(
            manifest={
                'sidebar_action': {
                    'default_panel': 'panel.html',
                    'browser_style': False,
                },
                'permissions': ['tabs'],
            },
            use_addon_manager='temporary',
            files={
                'panel.html': '''
        <!DOCTYPE html>
        <html>
          <head>
          <meta charset="utf-8">
          </head>
          <script src="panel.js" type="text/javascript"></script>
          <a id="testlink" href="http://mochi.test:8888">Bugzilla</a>
        </html>''',
                'panel.js': JS('''function sidebarScript() {
    browser.tabs.onUpdated.addListener(
      function onUpdated(tabId, changeInfo, tab) {
        if (
          changeInfo.status == "complete" &&
          tab.url == "http://mochi.test:8888/"
        ) {
          browser.tabs.remove(tab.id);
          browser.test.notifyPass("sidebar-click");
        }
      }
    );
    window.addEventListener(
      "load",
      () => {
        browser.test.sendMessage("sidebar-ready");
      },
      { once: true }
    );
  }'''),
            })

        extension.startup()
        extension.await_message('sidebar-ready')

        sidebar = self.browser.page(f'chrome-extension://{extension.id}/panel.html')
        head.click_in_sidebar(self, sidebar, '#testlink')
        extension.await_finish('sidebar-click')

        extension.unload()
