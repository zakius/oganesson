"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_perf_observers.js.

Firefox's script sets the links' hrefs through wrappedJSObject
(dubna#100) so that they load as page resources."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import data_routes, start_with_error_reports


class PerformanceObserverTest(FirefoxTest):
    hosts = ('a.example.com', 'b.example.com', 'c.example.com')
    routes = {
        **data_routes('file_sample.html'),
        '/data/file_download.txt': (200, {'Content-Type': 'text/plain'},
                                    b'This is a sample file used in download tests.\n'),
    }

    def test_perf_observers_cors(self):
        url = 'http://a.example.com/data/file_sample.html'
        extension = self.load_extension(
            manifest={
                'permissions': ['http://b.example.com/'],
                'content_scripts': [{'matches': [url], 'js': ['cs.js']}],
            },
            files={'cs.js': JS('''function () {
        let obs = new window.PerformanceObserver(list => {
          // The tab's icon: xpcshell has no tabs.
          list.getEntries().filter(e => !e.name.endsWith("/favicon.ico")).forEach(e => {
            browser.test.sendMessage("observed", {
              url: e.name,
              time: e.connectEnd,
              size: e.encodedBodySize,
            });
          });
        });
        obs.observe({ entryTypes: ["resource"] });

        let b = document.createElement("link");
        b.rel = "stylesheet";

        // Simulate page including a cross-origin resource from b.example.com.
        b.wrappedJSObject.href = "http://b.example.com/data/file_download.txt";
        document.head.appendChild(b);

        let c = document.createElement("link");
        c.rel = "stylesheet";

        // Simulate page including a cross-origin resource from c.example.com.
        c.wrappedJSObject.href = "http://c.example.com/data/file_download.txt";
        document.head.appendChild(c);
      }''')})
        page = self.open_tab(url)
        start_with_error_reports(extension, 'cs.js')
        b = extension.await_message('observed')
        c = extension.await_message('observed')
        if b['url'].startswith('http://c.'):
            b, c = c, b
        self.assertTrue(b['url'].startswith('http://b.'))
        self.assertGreater(b['time'], 0)
        self.assertEqual(b['size'], 46)
        self.assertTrue(c['url'].startswith('http://c.'))
        self.assertEqual(c['time'], 0)
        self.assertEqual(c['size'], 0)
        extension.unload()
        self.browser.close_target(page)
