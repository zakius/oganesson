"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_api_injection.js.

The add-on's code is Firefox's, as it is. The page's error is read from the
browser's log."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import data_routes, html
from harness import wait_for


class ContentScriptApiInjectionTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        **data_routes('file_sample.html'),
        '/data/file_privilege_escalation.html': html('''<!DOCTYPE HTML>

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
'''),
    }

    def test_contentscript_api_injection(self):
        extension = self.load_extension(
            manifest={
                'content_scripts': [{
                    'matches': ['http://example.com/data/file_sample.html'],
                    'js': ['content_script.js'],
                }],
                'web_accessible_resources': ['content_script_iframe.html'],
            },
            files={
                'content_script.js': JS('''() => {
        let iframe = document.createElement("iframe");
        iframe.src = browser.runtime.getURL("content_script_iframe.html");
        document.body.appendChild(iframe);
      }'''),
                'content_script_iframe.js': JS('''() => {
        window.location = `http://example.com/data/file_privilege_escalation.html`;
      }'''),
                'content_script_iframe.html': '''<!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
            <script type="text/javascript" src="content_script_iframe.js"></script>
          </head>
        </html>''',
            })
        extension.startup()

        offset = self.browser.log_path.stat().st_size

        def error():
            with open(self.browser.log_path, errors='replace') as log:
                log.seek(offset)
                return next((line for line in log if 'WebExt Privilege Escalation' in line), None)

        page = self.open_tab('http://example.com/data/file_sample.html')
        self.assertIn('WebExt Privilege Escalation: typeof(browser) = undefined',
                      wait_for(error, what="the page's error"),
                      'Document does not have `browser` APIs.')
        self.browser.close_target(page)
        extension.unload()
