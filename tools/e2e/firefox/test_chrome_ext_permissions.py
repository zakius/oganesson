"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_chrome_ext_permissions.html.

The add-ons' code is Firefox's, but for a dump() of Gecko's. Firefox turns its
permission prompt off; here the user clicks Allow. V8's text for a missing
browser.cookies differs from Gecko's "browser.cookies is undefined".

In Chromium, a content script's requests follow the page's CORS rules whatever
the add-on may access: that safeguard stays, so the port leaves out the fetch
that works in Firefox once the permission is there, and keeps the ones that
fail.
"""

import json

from extension_test_utils import JS
from firefox.head_mochitest import DIR, MochitestTest
from firefox.head_permissions import visible_buttons

ORIGIN = '*://example.com/'
PAGE_SCRIPT = JS('''function pageScript() {
      /* global PERMISSIONS */
      browser.test.onMessage.addListener(async msg => {
        if (msg == "set-cookie") {
          try {
            await browser.cookies.set({
              url: "http://example.com/",
              name: "COOKIE",
              value: "NOM NOM",
            });
            browser.test.sendMessage("set-cookie.result", {success: true});
          } catch (err) {
            browser.test.sendMessage("set-cookie.result",
                                     {success: false, message: err.message});
          }
        } else if (msg == "remove") {
          browser.permissions.remove(PERMISSIONS).then(result => {
            browser.test.sendMessage("remove.result", result);
          });
        } else if (msg == "request") {
          browser.test.withHandlingUserInput(() => {
            browser.permissions.request(PERMISSIONS).then(result => {
              browser.test.sendMessage("request.result", result);
            });
          });
        }
      });

      browser.test.sendMessage("page-ready");
    }''')


class ChromePermissionsTest(MochitestTest):

    def run_test(self, manifest_permissions, optional_permissions, check_fetch=True):
        """makeTest()."""
        extension = self.load_extension(
            background=JS('''function background() {
        browser.test.sendMessage("ready", browser.runtime.getURL("page.html"));
      }'''),
            manifest={
                'permissions': manifest_permissions,
                'optional_permissions': [*optional_permissions.get('permissions', []),
                                         *optional_permissions.get('origins', [])],
                'content_scripts': [{
                    'matches': ['http://mochi.test/*/file_sample.html'],
                    'js': ['content_script.js'],
                }],
            },
            files={
                'content_script.js': JS('''async () => {
          let url = new URL(window.location.pathname, "http://example.com/");
          fetch(url, {}).then(response => {
            browser.test.sendMessage("fetch.result", response.ok);
          }).catch(() => {
            browser.test.sendMessage("fetch.result", false);
          });
        }'''),
                'page.html': '<html><head><script src="page.js"></script></head></html>',
                'page.js': f'const PERMISSIONS = {json.dumps(optional_permissions)}; {PAGE_SCRIPT}',
            })
        extension.startup()

        def call(method):
            extension.send_message(method)

            def answered():
                for button in visible_buttons(self, 'Allow'):
                    self.browser.click_view(button)
                return any(message[0] == f'{method}.result' for message in extension.messages)
            self.wait_reports(answered, f'the result of {method}')
            return extension.await_message(f'{method}.result')

        def test_content_script():
            page = self.open_tab(f'http://mochi.test:8888{DIR}/file_sample.html')
            result = extension.await_message('fetch.result')
            self.browser.close_target(page)
            return result

        page = self.open_tab(extension.await_message('ready'))
        extension.await_message('page-ready')

        # Using the cookies API from an extension page should fail
        result = call('set-cookie')
        self.is_(result['success'], False, 'setting cookie failed')
        if 'cookies' in manifest_permissions:
            self.assertRegex(result['message'], '^Permission denied',
                             'setting cookie failed due to missing host permission')
        else:
            self.assertRegex(result['message'], 'Cannot read properties of undefined',
                             'setting cookie failed since cookies API is not present')

        # Making a cross-origin request from a content script should fail
        if check_fetch:
            self.is_(test_content_script(), False,
                     'fetch() failed from content script due to lack of host permission')

        self.is_(call('request'), True, 'permissions.request() succeeded')

        # Using the cookies API from an extension page should succeed
        self.is_(call('set-cookie')['success'], True, 'setting cookie succeeded')

        # Now revoke our permissions
        call('remove')

        # The cookies API should once again fail
        self.is_(call('set-cookie')['success'], False, 'setting cookie failed')

        # As should the cross-origin request from a content script
        if check_fetch:
            self.is_(test_content_script(), False,
                     'fetch() failed from content script due to lack of host permission')

        self.browser.close_target(page)
        extension.unload()

    def test_01_cookies_and_origin(self):
        self.run_test([], {'permissions': ['cookies'], 'origins': [ORIGIN]})

    def test_02_origin(self):
        self.run_test(['cookies'], {'origins': [ORIGIN]})

    def test_03_cookies(self):
        self.run_test([ORIGIN], {'permissions': ['cookies']}, check_fetch=False)
