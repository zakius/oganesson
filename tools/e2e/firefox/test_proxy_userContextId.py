"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_proxy_userContextId.js.

The add-on's code is Firefox's, as it is. Firefox's container 2,
firefox-container-2, is Work here too. Firefox's content page in that container is a tab that
the user opens from a link's "Open link in container" menu, on a page of the
port's own."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_containers

HTML = {'Content-Type': 'text/html'}


class ProxyUserContextIdTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/dummy': (200, HTML, b'<!DOCTYPE html><html></html>'),
        '/links': (200, HTML, b'<!DOCTYPE html><a href="/dummy">link</a>'),
    }

    def test_01_userContextId_proxy_onRequest(self):
        # This extension will succeed if it gets a request
        extension = self.load_extension(
            manifest={
                'permissions': ['proxy', '<all_urls>'],
            },
            background=JS(r'''function background() {
      browser.proxy.onRequest.addListener(
        async details => {
          // Port: not the connection that Chromium opens ahead for a link
          // under the pressed mouse, in the link's own container.
          if (details.url != "http://example.com/dummy" || details.type == "speculative") {
            return;
          }
          browser.test.assertEq(
            details.cookieStoreId,
            "firefox-container-2",
            "cookieStoreId is set"
          );
          browser.test.notifyPass("proxy.onRequest");
        },
        { urls: ["<all_urls>"] }
      );
    }'''))
        extension.startup()

        links = self.open_tab('http://example.com/links')
        content_page = head_containers.open_link_in_container(self, links, 'a', 'Work')
        self.browser.close_target(links)
        extension.await_finish('proxy.onRequest')
        extension.unload()
        self.browser.close_target(content_page)
