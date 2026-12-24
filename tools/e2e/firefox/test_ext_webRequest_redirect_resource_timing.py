"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_redirect_resource_timing.js.

The add-on's code is Firefox's, as it is. The page names an empty icon, whose
request would have an entry too.

It fails: Blink keeps a resource timing entry only for a response from an HTTP
address (ResourceResponse::ShouldPopulateResourceTiming()), and the redirected
request's response is from the add-on's own."""

from extension_test_utils import JS, FirefoxTest


class WebRequestRedirectResourceTimingTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/dummy': (200, {'Content-Type': 'text/html'},
                   b'<!DOCTYPE html><html><head><link rel="icon" href="data:,"></head></html>'),
    }

    # A request redirected to an add-on's resource reports a resource timing
    # entry under the original URL, and keeps the initiator type of the
    # original request.
    def test_01_resource_timing_for_extension_redirect(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['webRequest', 'webRequestBlocking', '*://example.com/*'],
                'web_accessible_resources': ['redirected.txt'],
            },
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        () => {
          return { redirectUrl: browser.runtime.getURL("redirected.txt") };
        },
        { urls: ["*://*/*file_redirect_me.txt*"] },
        ["blocking"]
      );
    }'''),
            files={
                'redirected.txt': 'redirected',
            })
        extension.startup()

        content_page = self.open_tab('http://example.com/dummy')
        result = content_page.eval(r'''(async () => {
            const url = "http://example.com/file_redirect_me.txt";
            const response = await fetch(url);
            const responseText = await response.text();
            const entries = performance.getEntriesByType("resource");
            return {
              responseText,
              entries: entries.map(e => ({
                name: e.name,
                initiatorType: e.initiatorType,
              })),
            };
        })()''')
        self.is_(result['responseText'], 'redirected',
                 'the request was redirected to the extension resource')
        self.is_(result['entries'],
                 [{'name': 'http://example.com/file_redirect_me.txt', 'initiatorType': 'fetch'}],
                 'one resource timing entry, under the original URL, with the initiator type of '
                 'the original request')

        self.browser.close_target(content_page)
        extension.unload()
