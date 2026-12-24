"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_redirect_mozextension.js.

The add-on's code is Firefox's, as it is. The tab closes before the add-on
goes, which here closes the tabs with the add-on's pages."""

from extension_test_utils import JS
from firefox.head import HttpsTest


class WebRequestRedirectMozExtensionTest(HttpsTest):

    # See: https://bugzilla.mozilla.org/show_bug.cgi?id=1573456
    def test_01_mozextension_page_loaded_in_extension_process(self):
        extension = self.load_extension(
            manifest={
                'permissions': [
                    'webRequest',
                    'webRequestBlocking',
                    'https://example.com/*',
                ],
                'web_accessible_resources': ['test.html'],
            },
            files={
                'test.html': '<!DOCTYPE html><script src="test.js"></script>',
                'test.js': JS(r'''() => {
        browser.test.assertTrue(
          browser.webRequest,
          "webRequest API should be available"
        );

        browser.test.sendMessage("test_done");
      }'''),
            },
            background=JS(r'''() => {
      browser.webRequest.onBeforeRequest.addListener(
        () => {
          return {
            redirectUrl: browser.runtime.getURL("test.html"),
          };
        },
        { urls: ["*://*/redir"] },
        ["blocking"]
      );
    }'''))
        extension.startup()

        content_page = self.open_tab('https://example.com/redir')
        extension.await_message('test_done')

        self.browser.close_target(content_page)
        extension.unload()
