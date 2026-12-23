"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sidebarAction_httpAuth.js.

The test server speaks plain HTTP, so the add-on's URLs do too; authenticate()
is what Firefox's authenticate.sjs does with this query. The user types the
login (head.log_in()). The browser's stored logins go with it at the end of
the test, so nothing clears them. The add-on's code is otherwise Firefox's.
"""

import base64

from firefox import head
from extension_test_utils import JS, FirefoxTest

PATH = '/browser/browser/components/extensions/test/browser/authenticate.sjs'


def authenticate(headers):
    login = 'Basic ' + base64.b64encode(b'user:pass').decode()
    if headers.get('Authorization') == login:
        return 200, {'Content-Type': 'application/xhtml+xml'}, b''
    return 401, {'WWW-Authenticate': 'basic realm="mochitest"'}, b''


class SidebarActionHttpAuthTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {PATH: authenticate}

    def test_sidebar_httpAuthPrompt(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['http://example.com/*'],
                'sidebar_action': {
                    'default_panel': 'sidebar.html',
                },
            },
            use_addon_manager='temporary',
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
        fetch(
          "http://example.com/browser/browser/components/extensions/test/browser/authenticate.sjs?user=user&pass=pass",
          { credentials: "include" }
        ).then(response => {
          browser.test.sendMessage("fetchResult", response.ok);
        });
      }'''),
            })
        extension.startup()

        # Extension fetch should trigger auth prompt.
        head.log_in(self, 'user', 'pass')

        self.assertTrue(extension.await_message('fetchResult'), 'Login should succeed.')
        extension.unload()
