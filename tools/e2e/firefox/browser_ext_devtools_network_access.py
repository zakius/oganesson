"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_devtools_network_access.js.

setEnterpriseGuards() is the ExtensionSettings policy, which the test sets
while the browser runs (head_devtools.set_enterprise_guards()). Firefox's pref
extensions.webextensions.restrictedDomains is the same policy for every add-on
("*"). https://example.com/ and https://example.org/ are plain HTTP here.

Chromium doesn't load an add-on's devtools page while the inspected page is
blocked for the add-on, where Firefox loads it and hides the requests. So the
first and the last task check that the page isn't there, and the last one that
it loads once the tab goes to a page that the add-on may access.

Left out: what an open devtools page gets after the policy changes, as DevTools
reads the policy when it opens, and that getContent() fails once the Network
panel is cleared, as DevTools keeps the content for the request's object."""

import json

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_devtools
from harness import wait_for

DUMMY_PATH = f'{head.DIR}file_dummy.txt'
ALLOWED_PAGE = f'http://example.com{head.DIR}file_dummy.html'
RESTRICTED_PAGE = ALLOWED_PAGE.replace('example.com', 'example.org')
RESTRICTED_DOMAINS = {'*': {'runtime_blocked_hosts': ['http://example.org']}}
# Firefox's file_dummy.html, with a script that fetches the URL its parent
# sends: the test's fetchFrom() for a frame. The response does not matter
# (cross-origin fetch may be rejected).
DUMMY_HTML = f'''<html>
<head>
<title>Dummy test page</title>
{head_devtools.ICON}
<script>
  addEventListener("message", async event => {{
    if (event.source === parent && event.data.fetch) {{
      await fetch(event.data.fetch).catch(() => {{}});
      parent.postMessage({{fetched: event.data.fetch}}, "*");
    }}
  }});
</script>
</head>
<body>
<p>Dummy test page</p>
</body>
</html>
'''.encode()

DEVTOOLS_PAGE_RESTRICTED_FROM_ALL = JS('''async function devtools_page_restricted_from_all() {
  browser.devtools.network.onRequestFinished.addListener(request => {
    browser.test.fail(`Unexpected onRequestFinished: ${request.request.url}`);
  });
  browser.test.sendMessage("devtools-page-loaded");
}''')

DEVTOOLS_PAGE_READS_CONTENT = JS(r'''async function devtools_page_reads_content() {
  // Expected request.getContent() for dummy.txt:
  const DUMMY_CONTENT = ["Dummy file content\n", "text/plain"];

  let lastRequest;
  browser.devtools.network.onRequestFinished.addListener(request => {
    if (request.request.url.includes("file_dummy.txt")) {
      browser.test.assertTrue(!lastRequest, "Should be only dummy request");
      lastRequest = request;
      request.getContent().then(res => {
        browser.test.assertDeepEq(DUMMY_CONTENT, res, "getContent() for dummy");
        browser.test.sendMessage("dummy_request_seen");
      });
    }
  });
  browser.test.sendMessage("devtools-page-loaded");
}''')

DEVTOOLS_PAGE_REPORT_REQUESTS = JS('''async function devtools_page_report_requests() {
  browser.devtools.network.onRequestFinished.addListener(request => {
    browser.test.sendMessage("requestFinished", request.request.url);
  });
  browser.test.onMessage.addListener(async msg => {
    browser.test.assertEq("getHAR", msg, "Expected msg");
    const harLog = await browser.devtools.network.getHAR();
    browser.test.sendMessage(
      "getHAR:done",
      harLog.entries.map(entry => entry.request.url)
    );
  });
  browser.test.sendMessage("devtools-page-loaded");
}''')


class DevToolsNetworkAccessTest(FirefoxTest):
    hosts = ('mochi.test', 'example.com', 'example.org')
    routes = {
        **head_devtools.ROUTES,
        DUMMY_PATH: (200, {'Content-Type': 'text/plain'}, b'Dummy file content\n'),
        f'{head.DIR}file_dummy.html': (200, head_devtools.HTML, DUMMY_HTML),
    }

    def tearDown(self):
        try:
            head_devtools.set_enterprise_guards(self, {})
        finally:
            super().tearDown()

    def load_devtools_extension(self, devtools_page):
        extension = self.load_extension(
            manifest={'devtools_page': 'devtools_page.html'},
            files={
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_page.js': devtools_page,
            })
        extension.startup()
        return extension

    def har_urls(self, extension):
        extension.send_message('getHAR')
        return extension.await_message('getHAR:done')

    def add_frame(self, tab, src, sandbox=False):
        """addFrame(): the index of the new frame in the page, once it has
        loaded."""
        return tab.eval(f'''new Promise(resolve => {{
            const iframe = document.createElement("iframe");
            if ({json.dumps(sandbox)}) {{
              iframe.sandbox = "allow-scripts";
            }}
            iframe.src = {json.dumps(src)};
            iframe.onload = () => resolve(frames.length - 1);
            document.body.append(iframe);
          }})''')

    def fetch_from_frame(self, tab, index, url):
        """fetchFrom() for the frame at `index` in the page."""
        tab.eval(f'''new Promise(resolve => {{
            addEventListener("message", function listener(event) {{
              if (event.data.fetched === {json.dumps(url)}) {{
                removeEventListener("message", listener);
                resolve();
              }}
            }});
            frames[{index}].postMessage({{fetch: {json.dumps(url)}}}, "*");
          }})''')

    def fetch_from_tab(self, tab, url):
        """fetchFrom() for the tab's page."""
        tab.eval(f'fetch({json.dumps(url)}).then(r => r.text()).catch(() => {{}}).then(() => 0)')

    def test_01_devtools_network_guarded_domains(self):
        tab = self.open_tab('http://example.com/')
        extension_with_guards = self.load_devtools_extension(DEVTOOLS_PAGE_RESTRICTED_FROM_ALL)
        head_devtools.set_enterprise_guards(self, {
            extension_with_guards.id: {
                'runtime_blocked_hosts': ['<all_urls>'],
                'runtime_allowed_hosts': [],
            },
        })

        extension = self.load_devtools_extension(DEVTOOLS_PAGE_READS_CONTENT)

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools-page-loaded')
        toolbox.wait_request_listener()

        # devtools_page_reads_content checks the response body.
        self.fetch_from_tab(tab, f'http://example.com{DUMMY_PATH}')
        extension.await_message('dummy_request_seen')

        head_devtools.check_no_devtools_page(self, extension_with_guards)

        toolbox.close()
        extension.unload()
        extension_with_guards.unload()
        self.browser.close_target(tab)

    def test_02_devtools_network_per_request_access(self):
        head_devtools.set_enterprise_guards(self, RESTRICTED_DOMAINS)

        tab = self.open_tab(ALLOWED_PAGE)
        extension = self.load_devtools_extension(DEVTOOLS_PAGE_REPORT_REQUESTS)
        request_finished_urls = []
        extension.on_message('requestFinished', request_finished_urls.append)

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools-page-loaded')
        toolbox.wait_request_listener()

        restricted = self.add_frame(tab, f'{RESTRICTED_PAGE}?restricted_frame')
        sandboxed_allowed = self.add_frame(
            tab, f'{ALLOWED_PAGE}?sandboxed_allowed_frame', sandbox=True)
        sandboxed_restricted = self.add_frame(
            tab, f'{RESTRICTED_PAGE}?sandboxed_restricted_frame', sandbox=True)

        self.fetch_from_tab(tab, 'http://example.com/?from_top')
        self.fetch_from_tab(tab, 'http://example.org/?to_restricted')
        self.fetch_from_frame(tab, restricted, 'http://example.com/?from_restricted_frame')
        self.fetch_from_frame(tab, sandboxed_allowed,
                              'http://example.com/?from_sandboxed_allowed_frame')
        self.fetch_from_frame(tab, sandboxed_restricted,
                              'http://example.com/?from_sandboxed_restricted_frame')
        # Requested last, so that hidden requests would have been reported by the
        # time that this request is reported.
        self.fetch_from_tab(tab, 'http://example.com/?sentinel')

        # In request order, which is the order of getHAR entries.
        visible_urls = [
            f'{ALLOWED_PAGE}?sandboxed_allowed_frame',
            'http://example.com/?from_top',
            # Requested by a sandboxed frame, matched by its precursor (example.com).
            'http://example.com/?from_sandboxed_allowed_frame',
            'http://example.com/?sentinel',
        ]
        hidden_urls = [
            'http://example.org/?to_restricted',
            f'{RESTRICTED_PAGE}?restricted_frame',
            f'{RESTRICTED_PAGE}?sandboxed_restricted_frame',
            'http://example.com/?from_restricted_frame',
            # Requested by a sandboxed frame, denied by its precursor (example.org).
            'http://example.com/?from_sandboxed_restricted_frame',
        ]
        wait_for(lambda: {*visible_urls, *hidden_urls} <= set(toolbox.request_urls()),
                 what='all requests to be in the network monitor')
        self.wait_reports(lambda: set(visible_urls) <= set(request_finished_urls),
                          'onRequestFinished of all accessible requests')

        self.is_(self.har_urls(extension), visible_urls,
                 'getHAR has only the accessible requests')
        for url in hidden_urls:
            self.check(url not in request_finished_urls,
                       f'onRequestFinished not fired for request: {url}')

        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)

    def test_03_devtools_network_restricted_top_level(self):
        head_devtools.set_enterprise_guards(self, RESTRICTED_DOMAINS)
        fetch_url = 'http://example.com/?from_allowed_page'

        tab = self.open_tab(RESTRICTED_PAGE)
        extension = self.load_devtools_extension(DEVTOOLS_PAGE_REPORT_REQUESTS)
        request_finished_urls = []
        extension.on_message('requestFinished', request_finished_urls.append)

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        head_devtools.check_no_devtools_page(self, extension)

        head_devtools.navigate_to_with_devtools_open(self, toolbox, tab, ALLOWED_PAGE)
        extension.await_message('devtools-page-loaded')
        toolbox.wait_request_listener()

        self.fetch_from_tab(tab, fetch_url)
        self.wait_reports(lambda: fetch_url in request_finished_urls,
                          'onRequestFinished for the request of the allowed page')
        self.check(fetch_url in self.har_urls(extension),
                   'getHAR has the request of the allowed page')
        self.is_([url for url in [*request_finished_urls, *self.har_urls(extension)]
                  if url.startswith('http://example.org/')], [],
                 "The restricted page's requests are hidden")

        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)
