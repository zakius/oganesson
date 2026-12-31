"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_secfetch.js.

The add-ons' code is Firefox's, without its branch for Manifest V2.

Differences kept on purpose:
- For a request to a host that the add-on has access to, Chromium sends
  Sec-Fetch-Site: none from the add-on's own pages, as for a request that the
  user makes, and Firefox same-origin. Those two values are left out.
- The Manifest V2 content script's requests with the page's own fetch(), through
  `content`, are left out (dubna#100). Its cross-origin request without
  permission goes by CORS, where Firefox refuses it (its bug 1605197), and its
  PUT request has the page's Origin, which it has not in Firefox."""

import json

from extension_test_utils import JS, FirefoxTest
from firefox.head_dnr import serve_every_method

SITE = 'http://127.0.0.1'
PAGE_ORIGIN = 'http://127.0.0.2'
HEADERS = ('sec-fetch-site', 'sec-fetch-dest', 'sec-fetch-mode', 'sec-fetch-user', 'origin')


def return_headers(headers):
    return (200, {
        'Content-Type': 'text/plain',
        'Access-Control-Allow-Origin': '*',
        # For the CORS preflight request.
        'Access-Control-Allow-Methods': 'GET, PUT',
    }, json.dumps({name: headers[name] for name in HEADERS if name in headers}).encode())


def expected(site, origin=None):
    headers = {'sec-fetch-site': site, 'sec-fetch-mode': 'cors', 'sec-fetch-dest': 'empty'}
    return {**headers, 'origin': origin} if origin else headers


BACKGROUND = JS('''async function background() {
      let site = await new Promise(resolve => {
        browser.test.onMessage.addListener(msg => {
          resolve(msg);
        });
      });

      let results = await Promise.all([
        fetch(`${site}/return_headers`).then(res => res.json()),
        // Non GET or HEAD request, triggers CORS preflight.
        fetch(`${site}/return_headers`, { method: "PUT" }).then(res =>
          res.json()
        ),
      ]);
      browser.test.sendMessage("background_results", results);
    }''')

CONTENT_SCRIPT = JS('''async function contentScript() {
  if (browser.runtime.getManifest().manifest_version === 3) {
    // In MV3, there is no content variable.
    browser.test.assertEq(typeof content, "undefined", "no .content in MV3");
  }
  // In MV3, window.fetch is the original fetch with the page's principal.
  let content_fetch = window.fetch.bind(window);
  let results = await Promise.allSettled([
    // A cross-origin request from the content script.
    fetch("http://127.0.0.1/return_headers").then(res => res.json()),
    // A cross-origin request that behaves as if it was sent by the content it
    // self.
    content_fetch("http://127.0.0.1/return_headers").then(res => res.json()),
    // A same-origin request that behaves as if it was sent by the content it
    // self.
    content_fetch("http://127.0.0.2/return_headers").then(res => res.json()),
    // A same-origin request from the content script.
    fetch("http://127.0.0.2/return_headers").then(res => res.json()),
    // Non GET or HEAD request, triggers CORS preflight.
    fetch("http://127.0.0.2/return_headers", { method: "PUT" }).then(res =>
      res.json()
    ),
  ]);

  results = results.map(({ value, reason }) => value ?? reason.message);

  browser.test.sendMessage("content_results", results);
}''')

CONTENT_HEADERS = [
    # Cross-origin requests from the content script, then as the page's.
    expected('cross-site', PAGE_ORIGIN),
    expected('cross-site', PAGE_ORIGIN),
    # Same-origin requests, the last one with PUT.
    expected('same-origin'),
    expected('same-origin'),
    expected('same-origin', PAGE_ORIGIN),
]


class SecFetchTest(FirefoxTest):
    # Sec-Fetch headers go only to potentially trustworthy origins, which
    # these are without HTTPS.
    hosts = ('127.0.0.1', '127.0.0.2')
    routes = {
        '/page.html': (200, {'Content-Type': 'text/html', 'Access-Control-Allow-Origin': '*'}, b''),
        '/return_headers': return_headers,
    }

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        serve_every_method(cls.server)

    def run_sec_fetch_test(self, manifest_version, permission):
        hosts = [f'{PAGE_ORIGIN}/*']
        manifest = {'manifest_version': manifest_version,
                    'content_scripts': [{'matches': hosts, 'js': ['content_script.js']}]}
        if manifest_version == 3:
            manifest['granted_host_permissions'] = True
            manifest['host_permissions'] = hosts
        if permission:
            manifest['host_permissions'] = [*hosts, f'{SITE}/*']
        extension = self.load_extension(manifest=manifest, background=BACKGROUND,
                                        files={'content_script.js': CONTENT_SCRIPT})
        extension.startup()

        extension.send_message(SITE)
        results = extension.await_message('background_results')
        origin = f'chrome-extension://{extension.id}'
        if permission:
            expected_results = [expected('same-origin'), expected('same-origin', origin)]
            for headers in (*results, *expected_results):
                headers.pop('sec-fetch-site')
        else:
            expected_results = [expected('cross-site', origin)] * 2
        self.assertEqual(results, expected_results)

        page = self.open_tab(f'{PAGE_ORIGIN}/page.html')
        results = extension.await_message('content_results')
        expected_results = list(CONTENT_HEADERS)
        if manifest_version == 2:
            del results[1:3]  # The page's own fetch().
            del expected_results[1:3]
            if permission:
                expected_results[0] = expected('cross-site')
        self.assertEqual(results, expected_results)
        self.browser.close_target(page)
        extension.unload()

    def test_01_fetch_without_permissions_mv2(self):
        self.run_sec_fetch_test(2, permission=False)

    def test_02_fetch_with_permissions_mv2(self):
        self.run_sec_fetch_test(2, permission=True)

    def test_03_fetch_without_permissions_mv3(self):
        self.run_sec_fetch_test(3, permission=False)

    def test_04_fetch_with_permissions_mv3(self):
        self.run_sec_fetch_test(3, permission=True)
