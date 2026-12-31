"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_restrictedHeaders.js.

The add-ons' code is Firefox's, as it is. Firefox doesn't let a Manifest V3
add-on change the response headers below, and lets a Manifest V2 one."""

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

# The header, the site's value, and the first and the second add-on's.
CASES = (
    ('cross-origin-embedder-policy', 'require-corp', 'credentialless', 'unsafe-none'),
    ('cross-origin-opener-policy', 'same-origin', 'same-origin-allow-popups', 'unsafe-none'),
    ('cross-origin-resource-policy', 'same-origin', 'same-site', 'cross-origin'),
    ('x-frame-options', 'deny', 'sameorigin', 'allow-from=http://example.com'),
    ('access-control-allow-credentials', 'true', 'false', 'false'),
    ('access-control-allow-methods', '*', '', 'GET'),
)


MV2 = {'permissions': ['webRequest', 'webRequestBlocking', '*://example.net/test/*']}
MV3 = {
    'manifest_version': 3,
    'permissions': ['webRequest', 'webRequestBlocking'],
    'host_permissions': ['*://example.net/test/*'],
    'granted_host_permissions': True,
}


class WebRequestRestrictedHeadersTest(FirefoxTest):
    hosts = ('example.net',)
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'')}

    def check(self, name, site_value, changes, expected):
        """`changes`: each add-on's manifest and its value for the header."""
        extensions = []
        for manifest, value in changes:
            extension = self.load_extension(manifest=manifest, background=BACKGROUND)
            extension.startup()
            extension.await_message('bgpage:ready')
            extension.send_message('header-to-set', {'name': name, 'value': value})
            extension.await_message('header-to-set:done')
            extensions.append(extension)
        self.server.routes['/test/response-header'] = (200, {name: site_value} if site_value else {}, b'')
        query = '?' + urlencode({'name': name, 'value': site_value}) if site_value else ''
        content_fetch(self, 'http://example.net/', f'http://example.net/test/response-header{query}')
        for extension in extensions:
            self.assertEqual(extension.await_message('on-completed:response-headers'),
                             [{'name': name, 'value': expected}] if expected else [])
        for extension in extensions:
            extension.unload()

    def test_01_changes_to_restricted_response_headers(self):
        for name, site_value, first, second in CASES:
            with self.subTest('A Manifest V3 add-on changes the header', header=name):
                self.check(name, site_value, [(MV3, first)], site_value)
            with self.subTest('A Manifest V3 add-on adds the header', header=name):
                self.check(name, None, [(MV3, first)], None)
            with self.subTest('A Manifest V2 add-on changes it too', header=name):
                self.check(name, site_value, [(MV3, first), (MV2, second)], second)
