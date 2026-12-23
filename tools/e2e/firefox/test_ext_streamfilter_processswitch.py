"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_streamfilter_processswitch.html.

The add-on's code is Firefox's, but for http instead of https, which the
harness's server doesn't speak. The test page is a page of example.com. Its
<iframe> goes from example.com to example.org, to another process, and the test
reads its text there, through the frame's own DevTools target."""

import json

from extension_test_utils import JS, FirefoxTest

TEST_URL = 'http://example.com/tests/file_streamfilter.txt'
CROSS_ORIGIN_URL = 'http://example.org/tests/file_streamfilter.txt'


class StreamfilterProcessSwitchTest(FirefoxTest):
    hosts = ('example.com', 'example.org')
    routes = {
        '/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><body></body>'),
        '/tests/file_streamfilter.txt': (200, {'Content-Type': 'text/plain'}, b'Middle\n'),
    }

    def load_iframe(self, page, url):
        page.eval(f"""new Promise(resolve => {{
            const iframe = document.querySelector('iframe') ||
                document.body.appendChild(document.createElement('iframe'));
            iframe.addEventListener('load', () => resolve(0), {{once: true}});
            iframe.src = {json.dumps(url)};
        }})""")

    def test_01_process_switch(self):
        page = self.open_tab('http://example.com/')
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', 'webRequestBlocking', '<all_urls>']},
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        ({ requestId }) => {
          const filter = browser.webRequest.filterResponseData(requestId);
          filter.onerror = () => browser.test.fail(
            `Unexpected filterResponseData error: ${filter.error}`
          );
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
            "http://example.org/*/file_streamfilter.txt",
          ],
        },
        ["blocking"]
      );
    }'''))
        extension.startup()

        self.load_iframe(page, TEST_URL)
        self.load_iframe(page, CROSS_ORIGIN_URL)

        frame = self.browser.page(CROSS_ORIGIN_URL)
        try:
            self.is_(frame.eval('document.body.textContent'), 'Middle\n End',
                     'Correctly intercepted page content')
        finally:
            frame.close()
        extension.unload()
