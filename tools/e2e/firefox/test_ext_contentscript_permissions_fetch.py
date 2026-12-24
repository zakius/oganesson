"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_permissions_fetch.js.

The add-on's page is Firefox's, as it is. Firefox's test grants and revokes
the optional permission behind the add-on's back; here a background that the
port adds asks the user for it, and gives it back. Left out: that the second
page has a new process."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import data_routes
from firefox.head_permissions import request


class ContentScriptPermissionsFetchTest(FirefoxTest):
    hosts = ('example.com', 'example.net')
    routes = data_routes('file_sample.html')

    def test_fetch_origin_permissions_change(self):
        extension = self.load_extension(
            manifest={
                'host_permissions': ['http://example.com/*'],
                'optional_permissions': ['http://example.net/*'],
            },
            files={
                'page.js': JS('''() => {
          fetch("http://example.net/data/file_sample.html")
            .then(req => req.text())
            .then(text => browser.test.sendMessage("done", { text }))
            .catch(e => browser.test.sendMessage("done", { error: e.message }));
        }'''),
                'page.html': '<!DOCTYPE html><meta charset="utf-8"><script src="page.js"></script>',
            },
            background=JS('''() => {
              browser.test.onMessage.addListener(async (method, permissions) => {
                browser.test.sendMessage(`${method}-done`, await browser.permissions[method](permissions));
              });
            }'''))
        extension.startup()
        origins = {'origins': ['http://example.net/*']}

        def fetch_in_page():
            page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
            result = extension.await_message('done')
            self.browser.close_target(page)
            return result

        granted, _ = request(self, extension, 'request-done', 'request', origins)
        self.assertTrue(granted)
        self.assertIn('Sample text', fetch_in_page().get('text', ''),
                      'Can read from granted optional host.')

        extension.send_message('remove', origins)
        self.assertTrue(extension.await_message('remove-done'))
        self.assertIn('Failed to fetch', fetch_in_page().get('error', ''))
        extension.unload()
