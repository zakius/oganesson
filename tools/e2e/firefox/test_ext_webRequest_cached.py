"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_cached.js.

The add-ons' code is Firefox's, but for what follows from one difference kept
on purpose: Firefox caches an answer with the headers that add-ons gave it, and
Chromium with the server's. So an add-on's change never outlives the add-on
here, and its listener changes a cached answer as it changed the first one.

- The first test checks that the cached answer has no header of the add-on's,
  where Firefox checks that it has one.
- Left out: test_addCSPHeaders, whose page has the cached policy and a second
  one, and the second load in test_addContentTypeHeaders, which expects the
  add-on's type from the cache and the 304 of the server. Chromium's cache
  answers that load with its own 200.

The server lets the browser cache its page, as httpd.js's Last-Modified does."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_dnr import content_fetch

BASE_URL = 'http://example.com'
FETCH_ORIGIN = 'http://example.com/data/file_sample.html'
MANIFEST = {'permissions': ['webRequest', 'webRequestBlocking', 'http://example.com/']}


class WebRequestCachedTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/data/file_sample.html':
            (200, {'Content-Type': 'text/html', 'Cache-Control': 'max-age=600'},
             b'<!DOCTYPE html><title>file sample</title>Sample text'),
        '/status': (200, {'content-type': 'text/html', 'Etag': '1234567890'}, b'ok'),
    }

    # This test initialises a cache entry with a CSP header, then
    # loads the cached entry and replaces the CSP header with
    # a new one.  We test in onResponseStarted that the header
    # is what we expect.
    def test_01_replaceResponseHeaders(self):
        extension = self.load_extension(manifest=MANIFEST, background=JS(r'''function background() {
      function replaceHeader(headers, newHeader) {
        headers = headers.filter(header => header.name !== newHeader.name);
        headers.push(newHeader);
        return headers;
      }
      let testHeaders = [
        {
          name: "Content-Security-Policy",
          value: "object-src 'none'; script-src 'none'",
        },
        {
          name: "Content-Security-Policy",
          value: "object-src 'none'; script-src https:",
        },
      ];
      browser.webRequest.onHeadersReceived.addListener(
        details => {
          if (!details.fromCache) {
            // Add a CSP header on the initial request
            details.responseHeaders.push(testHeaders[0]);
            return {
              responseHeaders: details.responseHeaders,
            };
          }
          // Port: the cached response has the server's headers.
          let header = details.responseHeaders.filter(header => {
            browser.test.log(`header ${header.name} = ${header.value}`);
            return header.name == "Content-Security-Policy";
          });
          browser.test.assertEq(
            0,
            header.length,
            "the cache has the server's headers"
          );
          return {
            responseHeaders: replaceHeader(
              details.responseHeaders,
              testHeaders[1]
            ),
          };
        },
        {
          urls: ["http://example.com/*/file_sample.html?r=*"],
        },
        ["blocking", "responseHeaders"]
      );
      browser.webRequest.onResponseStarted.addListener(
        details => {
          let needle = details.fromCache ? testHeaders[1] : testHeaders[0];
          let header = details.responseHeaders.filter(header => {
            browser.test.log(`header ${header.name} = ${header.value}`);
            return header.name == needle.name && header.value == needle.value;
          });
          browser.test.assertEq(
            header.length,
            1,
            "header exists with correct value"
          );
          if (details.fromCache) {
            browser.test.sendMessage("from-cache");
          }
        },
        {
          urls: ["http://example.com/*/file_sample.html?r=*"],
        },
        ["responseHeaders"]
      );
    }'''))
        extension.startup()

        url = f'{BASE_URL}/data/file_sample.html?r=1'
        content_fetch(self, FETCH_ORIGIN, url)
        content_fetch(self, FETCH_ORIGIN, url)
        extension.await_message('from-cache')

        extension.unload()

    def test_02_addContentTypeHeaders(self):
        extension = self.load_extension(manifest=MANIFEST, background=JS(r'''function background() {
      browser.webRequest.onHeadersReceived.addListener(
        details => {
          browser.test.log(`onHeadersReceived ${JSON.stringify(details)}\n`);
          if (!details.fromCache) {
            browser.test.sendMessage("statusCode", details.statusCode);
            const mime = details.responseHeaders.find(header => {
              return header.value && header.name === "content-type";
            });
            if (mime) {
              mime.value = "text/plain";
            } else {
              details.responseHeaders.push({
                name: "content-type",
                value: "text/plain",
              });
            }
            return {
              responseHeaders: details.responseHeaders,
            };
          }
        },
        {
          urls: ["http://example.com/status*"],
        },
        ["blocking", "responseHeaders"]
      );
      browser.webRequest.onCompleted.addListener(
        details => {
          browser.test.log(`onCompleted ${JSON.stringify(details)}\n`);
          const mime = details.responseHeaders.find(header => {
            return header.value && header.name === "content-type";
          });
          browser.test.sendMessage("contentType", mime.value);
        },
        {
          urls: ["http://example.com/status*"],
        },
        ["responseHeaders"]
      );
    }'''))
        extension.startup()

        content_page = self.open_tab(f'{BASE_URL}/status')
        self.is_(extension.await_message('statusCode'), 200, 'status OK')
        self.is_(extension.await_message('contentType'), 'text/plain', 'plain text header')
        self.browser.close_target(content_page)

        extension.unload()
