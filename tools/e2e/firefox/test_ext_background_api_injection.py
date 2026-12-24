"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_background_api_injection.js.

The add-on's code is Firefox's, but for a message once it has run. The page that
its background goes to is Firefox's data/file_privilege_escalation.html.

A difference kept on purpose: in Firefox the page loads in the background's
place, without the add-on APIs, and its error says so. Here the background
can't leave the add-on's pages, as in Chromium, so the port checks that the
page is never asked for and that no page of the add-on's logs that error (a
CONSOLE line of the browser's log).
"""

import time

from extension_test_utils import JS, FirefoxTest

ESCALATION = b'''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
</head>
<body>
  <script type="text/javascript">
    "use strict";
    throw new Error(`WebExt Privilege Escalation: typeof(browser) = ${typeof(browser)}`);
  </script>
</body>
</html>
'''

PAGE = '/data/file_privilege_escalation.html'


class BackgroundApiInjectionTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {PAGE: (200, {'Content-Type': 'text/html'}, ESCALATION)}

    def escalation_message(self):
        with open(self.browser.log_path, errors='replace') as log:
            return next((line for line in log if 'WebExt Privilege Escalation' in line), None)

    def test_01_background_window(self):
        extension = self.load_extension(background=JS('''function background() {
      browser.test.log("background script executed");
      window.location =
        "http://example.com/data/file_privilege_escalation.html";
      browser.test.sendMessage("background-ran");
    }'''))
        # The background asks to leave its page before the page has loaded.
        extension.ready = True

        extension.startup()

        extension.await_message('background-ran')
        time.sleep(2)
        self.assertNotIn(PAGE, self.server.requests, 'The background stays on its page.')
        self.assertIsNone(self.escalation_message())

        extension.unload()
