"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_background_api_injection.js.

The add-on's code is Firefox's, as it is. The page that its background goes to
is Firefox's data/file_privilege_escalation.html. Firefox reads the page's
error from its console service; here it is a CONSOLE line of the browser's log.
"""

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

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


class BackgroundApiInjectionTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/data/file_privilege_escalation.html':
              (200, {'Content-Type': 'text/html'}, ESCALATION)}

    def escalation_message(self):
        with open(self.browser.log_path, errors='replace') as log:
            return next((line for line in log if 'WebExt Privilege Escalation' in line), None)

    def test_01_background_window(self):
        extension = self.load_extension(background=JS('''function background() {
      browser.test.log("background script executed");
      window.location =
        "http://example.com/data/file_privilege_escalation.html";
    }'''))
        # The background leaves its page before the page has loaded.
        extension.ready = True

        extension.startup()

        message = wait_for(self.escalation_message, what="the page's error")
        self.assertIn('WebExt Privilege Escalation: typeof(browser) = undefined', message,
                      'Document does not have `browser` APIs.')

        extension.unload()
