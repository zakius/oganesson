"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_userContextId.js.

The add-on's code is Firefox's, as it is. Firefox's container 2,
firefox-container-2, is Work here too. Firefox's content page in that container
is a tab that the user opens from a link's "Open link in container" menu, on a
page of the port's own, which loads before the add-on does."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_containers

HTML = {'Content-Type': 'text/html'}


class WebRequestUserContextIdTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/dummy': (200, HTML, b'<!DOCTYPE html><html><link rel="icon" href="data:,"></html>'),
        '/links': (200, HTML, b'<!DOCTYPE html><link rel="icon" href="data:,">'
                              b'<a href="/dummy">link</a>'),
    }

    def test_01_userContextId_webrequest(self):
        links = self.open_tab('http://example.com/links')
        extension = self.load_extension(
            manifest={
                'permissions': ['webRequest', 'webRequestBlocking', '<all_urls>'],
            },
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        async details => {
          browser.test.assertEq(
            details.cookieStoreId,
            "firefox-container-2",
            "cookieStoreId is set"
          );
          browser.test.notifyPass("webRequest");
        },
        { urls: ["<all_urls>"] },
        ["blocking"]
      );
    }'''))
        extension.startup()

        content_page = head_containers.open_link_in_container(self, links, 'a', 'Work')
        extension.await_finish('webRequest')

        extension.unload()
        self.browser.close_target(links)
        self.browser.close_target(content_page)
