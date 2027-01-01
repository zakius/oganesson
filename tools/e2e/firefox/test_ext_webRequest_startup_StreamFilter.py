"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_startup_StreamFilter.js.

The add-on's code is Firefox's, as it is. Firefox's restart of the add-on
manager is a restart of the browser from the profile, which keeps the listener
that early requests wait for (restart_from_profile()). Firefox fetches the
filtered URL while it holds the background page back; here a page that the
browser opens as it starts, from its command line, fetches it as it loads
(test_ext_proxy_startup.py). The background is slow for less than the second
that a request waits at most."""

import json

from extension_test_utils import JS, FirefoxTest

DATA = """<!DOCTYPE html>
<html>
<body>
  <h1>This is a modified page</h1>
</body>
</html>"""
HTML = {'Content-Type': 'text/html'}


class StartupStreamFilterTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/early': (200, HTML, b"""<!DOCTYPE html><script>
const fetched = fetch("http://example.com/data/file_sample.html").then(r => r.text());
</script>"""),
        '/data/file_sample.html': (200, HTML, b'<!DOCTYPE HTML><div id="test">Sample text</div>'),
    }

    # Test that a blocking listener that uses filterResponseData() works
    # properly for a request made as the browser starts.
    def test_01_StreamFilter_at_restart(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={'permissions': ['webRequest', 'webRequestBlocking', 'http://example.com/']},
            background=JS(r'''function background(data) {
    // Port: Firefox's test holds the background page back.
    const start = Date.now();
    while (Date.now() - start < 500) {}
    browser.webRequest.onBeforeRequest.addListener(
      details => {
        let filter = browser.webRequest.filterResponseData(details.requestId);
        filter.onstop = () => {
          let encoded = new TextEncoder().encode(data);
          filter.write(encoded);
          filter.close();
        };
      },
      { urls: ["http://example.com/data/file_sample.html"] },
      ["blocking"]
    );
  }''', json.dumps(DATA)))
        extension.startup()

        self.restart_from_profile('http://example.com/early')
        page = self.browser.page('http://example.com/early')
        page.wait_loaded('http://example.com/early')
        self.is_(page.eval('fetched'), DATA,
                 'Stream filter was properly installed for a load during startup')
        extension.unload()
