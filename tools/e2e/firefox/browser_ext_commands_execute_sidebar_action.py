"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_commands_execute_sidebar_action.js.

Firefox loads the add-on with `startupReason: "APP_STARTUP"`: here the browser
starts with it (use_addon_manager='permanent'). `EventUtils.synthesizeKey()` is
a real key press in the browser window. The add-on's code is Firefox's, as it
is.
"""

from firefox import head
from extension_test_utils import JS, FirefoxTest


class CommandsExecuteSidebarActionTest(FirefoxTest):

    def test_01_execute_sidebar_action(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'commands': {
                    '_execute_sidebar_action': {
                        'suggested_key': {
                            'default': 'Alt+Shift+J',
                        },
                    },
                },
                'sidebar_action': {
                    'default_panel': 'sidebar.html',
                },
            },
            files={
                'sidebar.html': '''
        <!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
            <script src="sidebar.js"></script>
          </head>
        </html>
      ''',
                'sidebar.js': JS('''function () {
        browser.runtime.sendMessage("from-sidebar-action");
      }'''),
            },
            background=JS('''function background() {
      browser.runtime.onMessage.addListener(msg => {
        if (msg == "from-sidebar-action") {
          browser.test.notifyPass("execute-sidebar-action-opened");
        }
      });
    }'''))

        extension.startup()
        self.check(not head.sidebar_is_open(self),
                   'Sidebar box is not visible after "not-first" startup.')
        # Send the key to open the sidebar.
        self.browser.key('alt+shift+j')
        extension.await_finish('execute-sidebar-action-opened')
        extension.unload()
