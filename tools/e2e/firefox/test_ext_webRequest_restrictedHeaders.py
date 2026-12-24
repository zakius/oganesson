"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_restrictedHeaders.js.

The add-on's code is Firefox's, as it is. Firefox doesn't let a Manifest V3
add-on change the response headers below, and lets a Manifest V2 one. Here no
Manifest V3 add-on changes a response header with webRequest, because this
browser has no blocking listeners there, so the port keeps the Manifest V2
add-on and leaves the Manifest V3 one out of each task."""

from urllib.parse import urlencode

from extension_test_utils import JS, FirefoxTest
from firefox.head_dnr import content_fetch

BACKGROUND = JS(r'''function background() {
    const { manifest_version } = browser.runtime.getManifest();
    let headerToSet = undefined;
    browser.test.onMessage.addListener(function (msg, arg) {
      if (msg !== "header-to-set") {
        return;
      }
      headerToSet = arg;
      browser.test.sendMessage("header-to-set:done");
    });
    browser.webRequest.onHeadersReceived.addListener(
      e => {
        browser.test.log(`onHeadersReceived ${e.requestId} ${e.url}`);
        if (headerToSet === undefined) {
          browser.test.fail(
            "extension called before headerToSet option was set"
          );
        }
        if (typeof headerToSet?.name == "string") {
          const existingHeader = e.responseHeaders.filter(
            i => i.name.toLowerCase() === headerToSet.name
          )[0];
          e.responseHeaders = e.responseHeaders.filter(
            i => i.name.toLowerCase() != headerToSet.name
          );
          // Omit the header if the value isn't set, change the header otherwise.
          if (headerToSet.value != null) {
            e.responseHeaders.push({
              name: headerToSet.name,
              value: headerToSet.value,
            });
          }
          browser.test.log(
            `Test Extension MV${manifest_version} (${browser.runtime.id}) sets responseHeader: "${headerToSet.name}"="${headerToSet.value}" (was originally set to "${existingHeader?.value})"`
          );
        }
        return { responseHeaders: e.responseHeaders };
      },
      { urls: ["*://example.net/test/*"] },
      ["blocking", "responseHeaders"]
    );
    browser.webRequest.onCompleted.addListener(
      e => {
        browser.test.log(`onCompletedReceived ${e.requestId} ${e.url}`);
        const responseHeaders = e.responseHeaders.filter(
          i => i.name.toLowerCase() === headerToSet.name
        );

        browser.test.sendMessage(
          "on-completed:response-headers",
          responseHeaders
        );
      },
      { urls: ["*://example.net/test/*"] },
      ["responseHeaders"]
    );
    browser.test.sendMessage("bgpage:ready");
  }''')

# The header, the site's value and the add-on's.
CASES = (
    ('cross-origin-embedder-policy', 'require-corp', 'unsafe-none'),
    ('cross-origin-opener-policy', 'same-origin', 'unsafe-none'),
    ('cross-origin-resource-policy', 'same-origin', 'cross-origin'),
    ('x-frame-options', 'deny', 'allow-from=http://example.com'),
    ('access-control-allow-credentials', 'true', 'false'),
    ('access-control-allow-methods', '*', 'GET'),
)


class WebRequestRestrictedHeadersTest(FirefoxTest):
    hosts = ('example.net',)
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'')}

    def test_01_changes_to_restricted_response_headers(self):
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', 'webRequestBlocking', '*://example.net/test/*']},
            background=BACKGROUND)
        extension.startup()
        extension.await_message('bgpage:ready')
        for name, site_value, value in CASES:
            with self.subTest(header=name):
                self.server.routes['/test/response-header'] = (200, {name: site_value}, b'')
                extension.send_message('header-to-set', {'name': name, 'value': value})
                extension.await_message('header-to-set:done')
                query = urlencode({'name': name, 'value': site_value})
                content_fetch(self, 'http://example.net/',
                              f'http://example.net/test/response-header?{query}')
                self.assertEqual(extension.await_message('on-completed:response-headers'),
                                 [{'name': name, 'value': value}])
        extension.unload()
