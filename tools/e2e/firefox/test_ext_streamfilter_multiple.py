"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_streamfilter_multiple.html.

The add-ons' code is Firefox's, but for the test page's path and http instead
of https, which the harness's server doesn't speak. The test page is a page of
example.org, whose <iframe> loads the filtered document."""

import json

from extension_test_utils import JS, FirefoxTest

TEST_URL = 'http://example.org/tests/file_streamfilter.txt'
MANIFEST = {'permissions': ['webRequest', 'webRequestBlocking', '<all_urls>']}


class StreamfilterMultipleTest(FirefoxTest):
    hosts = ('example.org',)
    routes = {
        '/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><body></body>'),
        '/tests/file_streamfilter.txt': (200, {'Content-Type': 'text/plain'}, b'Middle\n'),
    }

    def test_01_multiple(self):
        page = self.open_tab('http://example.org/')
        first_extension = self.load_extension(
            manifest=MANIFEST,
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        ({ requestId }) => {
          const filter = browser.webRequest.filterResponseData(requestId);
          filter.ondata = event => {
            filter.write(new TextEncoder().encode("Start "));
            filter.write(event.data);
            filter.disconnect();
          };
        },
        {
          urls: [
            "http://example.org/*/file_streamfilter.txt",
          ],
        },
        ["blocking"]
      );
    }'''))
        second_extension = self.load_extension(
            manifest=MANIFEST,
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        ({ requestId }) => {
          const filter = browser.webRequest.filterResponseData(requestId);
          filter.ondata = event => {
            filter.write(event.data);
          };
          filter.onstop = () => {
            filter.write(new TextEncoder().encode(" End"));
            filter.close();
          };
        },
        {
          urls: [
            "http://example.org/tests/file_streamfilter.txt",
          ],
        },
        ["blocking"]
      );
    }'''))
        first_extension.startup()
        second_extension.startup()

        content = page.eval(f"""(async () => {{
            const iframe = document.createElement('iframe');
            iframe.src = {json.dumps(TEST_URL)};
            document.body.appendChild(iframe);
            await new Promise(resolve => iframe.addEventListener('load', resolve, {{once: true}}));
            return iframe.contentDocument.body.textContent;
        }})()""")
        self.is_(content, 'Start Middle\n End', 'Correctly intercepted page content')

        first_extension.unload()
        second_extension.unload()
