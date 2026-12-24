"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_webRequest_ancestors.js.

Firefox's test uses Gecko's WebRequest module; an add-on's listener does the
same check here. Left out: test_ancestors_null, a background request of Gecko's
own code, which has no frame."""

from extension_test_utils import JS, FirefoxTest


class WebRequestAncestorsTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/data/file_sample.html': (200, {'Content-Type': 'text/html'},
                                   b'<!DOCTYPE HTML><link rel="icon" href="data:,">Sample text'),
    }

    def test_01_ancestors_exist(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['webRequest', 'webRequestBlocking', 'http://example.com/*'],
            },
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        details => {
          browser.test.assertEq(
            "object",
            typeof details.frameAncestors,
            "ancestors exists"
          );
          browser.test.sendMessage("done");
        },
        { urls: ["http://example.com/*"] },
        ["blocking"]
      );
    }'''))
        extension.startup()
        content_page = self.open_tab('http://example.com/data/file_sample.html')
        extension.await_message('done')
        self.browser.close_target(content_page)
        extension.unload()
