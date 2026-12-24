"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_incognito.js.

The add-ons' code is Firefox's, but for the first add-on's listener for private
requests: it also sends "private", so that the test knows that it ran, and the
one for the others names an unexpected URL. The private content page is a tab
of a private window."""

from extension_test_utils import JS, FirefoxTest
from firefox.head import close_window, open_private_window, window_of

DUMMY = 'http://example.com/dummy'
MANIFEST = {'permissions': ['webRequest', 'webRequestBlocking', '<all_urls>']}


class WebRequestIncognitoTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/dummy': (200, {'Content-Type': 'text/html'},
                   b'<!DOCTYPE html><html><link rel="icon" href="data:,"></html>'),
    }

    def test_01_incognito_webrequest_access(self):
        pb_extension = self.load_extension(
            incognito_override='spanning',
            manifest=MANIFEST,
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        async details => {
          browser.test.assertTrue(details.incognito, "incognito flag is set");
          browser.test.sendMessage("private", details.url);
        },
        { urls: ["<all_urls>"], incognito: true },
        ["blocking"]
      );

      browser.webRequest.onBeforeRequest.addListener(
        async details => {
          browser.test.assertFalse(
            details.incognito,
            "incognito flag is not set"
          );
          browser.test.notifyPass("webRequest.spanning");
        },
        { urls: ["<all_urls>"], incognito: false },
        ["blocking"]
      );
    }'''))
        pb_extension.startup()

        extension = self.load_extension(
            manifest=MANIFEST,
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        async details => {
          browser.test.assertFalse(
            details.incognito,
            "incognito flag is not set"
          );
          browser.test.notifyPass("webRequest");
        },
        { urls: ["<all_urls>"] },
        ["blocking"]
      );
    }'''))
        # Load non-incognito extension to check that private requests are
        # invisible to it.
        extension.startup()

        content_page = open_private_window(self)
        self.load_url(content_page, DUMMY)
        self.is_(pb_extension.await_message('private'), DUMMY, 'the private request was seen')
        close_window(self, window_of(self, content_page))

        content_page = self.open_tab(DUMMY)
        extension.await_finish('webRequest')
        pb_extension.await_finish('webRequest.spanning')
        self.browser.close_target(content_page)

        pb_extension.unload()
        extension.unload()
