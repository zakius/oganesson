"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_host.js.

The add-ons' code is Firefox's, as it is. Left out: test_host_header_guarded
and test_host_header_restricted, whose runtime_blocked_hosts of Firefox's
enterprise policy and pref extensions.webextensions.restrictedDomains this
browser doesn't have."""

import json

from extension_test_utils import JS, FirefoxTest
from firefox.head_dnr import content_fetch

BASE_URL = 'http://example.com'
FETCH_ORIGIN = 'http://example.com/dummy'


def return_headers(headers):
    values = {name.lower(): value for name, value in headers.items()}
    return 200, {'Content-Type': 'text/plain'}, json.dumps(values).encode()


class WebRequestHostTest(FirefoxTest):
    hosts = ('example.com', 'example.org')
    routes = {
        '/return_headers.sjs': return_headers,
        '/dummy': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html>ok'),
    }

    def get_extension(self, permission='<all_urls>'):
        return self.load_extension(
            manifest={
                'permissions': ['webRequest', 'webRequestBlocking', permission],
            },
            background=JS(r'''function background() {
      browser.webRequest.onBeforeSendHeaders.addListener(
        details => {
          details.requestHeaders.push({ name: "Host", value: "example.org" });
          return { requestHeaders: details.requestHeaders };
        },
        { urls: ["<all_urls>"] },
        ["blocking", "requestHeaders"]
      );
    }'''))

    def fetch_headers(self):
        result = content_fetch(self, FETCH_ORIGIN, f'{BASE_URL}/return_headers.sjs')
        return json.loads(result['body'])

    def test_01_host_header_accepted(self):
        extension = self.get_extension()
        extension.startup()
        self.is_(self.fetch_headers()['host'], 'example.org', 'Host header was set on request')
        extension.unload()

    def test_02_host_header_denied(self):
        extension = self.get_extension(f'{BASE_URL}/')
        extension.startup()
        self.is_(self.fetch_headers()['host'], 'example.com', 'Host header was not set on request')
        extension.unload()
