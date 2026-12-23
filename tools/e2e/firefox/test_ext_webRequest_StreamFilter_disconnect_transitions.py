"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_StreamFilter_disconnect_transitions.js.

The add-on's code is Firefox's, as it is, and so are the response's size, its
compression and the number of requests, which make the races that the test is
for more likely. describe_corruption() is Firefox's describeCorruption()."""

import json
import zlib

from extension_test_utils import JS, FirefoxTest

# 1 MB of lines, each unique, which compress about 1:25.
BODY = ''.join(f'/*{str(i).rjust(8, "0").ljust(59, "x")}*/\n' for i in range(16384))
REQUESTS = 32


def describe_corruption(text, expected):
    first = next((i for i, (a, b) in enumerate(zip(text, expected)) if a != b),
                 min(len(text), len(expected)))
    kind = 'reordered' if len(text) == len(expected) else 'lost data'
    return (f'{kind}: length {len(text)} (expected {len(expected)}), first difference at '
            f'{first}: got {text[first:first + 10]!r}, expected {expected[first:first + 10]!r}')


class StreamFilterDisconnectTransitionsTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/big.js': (200, {'Content-Type': 'text/javascript', 'Content-Encoding': 'deflate',
                          'Cache-Control': 'no-store'}, zlib.compress(BODY.encode())),
        '/dummy': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html>Dummy'),
    }

    @staticmethod
    def fetch(page, url):
        """ExtensionTestUtils.fetch(): what `page` gets for `url`."""
        return page.eval(f'fetch({json.dumps(url)}).then(r => r.text())')

    def test_01_disconnect_keeps_body_intact(self):
        page = self.open_tab('http://example.com/dummy')
        self.assertEqual(self.fetch(page, 'http://example.com/big.js?sanity_check'), BODY)
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', 'webRequestBlocking', 'http://example.com/*']},
            background=JS(r'''function background() {
      const prefix = new TextEncoder().encode("/*PREFIX_FROM_FILTER_WRITE*/");
      browser.webRequest.onBeforeRequest.addListener(
        details => {
          let filter = browser.webRequest.filterResponseData(details.requestId);
          filter.onstart = () => {
            filter.write(prefix);
            filter.disconnect();
          };
          filter.onerror = () => {
            browser.test.fail(`Unexpected filter error: ${filter.error}`);
          };
        },
        { urls: ["http://example.com/big.js*"] },
        ["blocking"]
      );
    }'''))
        extension.startup()

        expected = '/*PREFIX_FROM_FILTER_WRITE*/' + BODY
        corrupted = []
        for i in range(REQUESTS):
            text = self.fetch(page, f'http://example.com/big.js?n={i}')
            if text != expected:
                corrupted.append(f'request {i}: {describe_corruption(text, expected)}')
        extension.unload()
        self.assertEqual(corrupted, [])
