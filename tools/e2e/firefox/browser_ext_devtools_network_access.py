"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_devtools_network_access.js.

setEnterpriseGuards() is the ExtensionSettings policy, which the test sets
while the browser runs (head_devtools.set_enterprise_guards()). Firefox's pref
extensions.webextensions.restrictedDomains is the same policy for every add-on
("*"). https://example.com/ and https://example.org/ are plain HTTP here.

Two tasks fail on what Chromium does otherwise. It doesn't load an add-on's
devtools page at all while the inspected page is blocked for the add-on, where
Firefox loads it and hides the requests: the first task waits for the page of
the add-on that is guarded from all URLs, and the last one for the page on a
restricted tab. And DevTools reads the policy when it opens, so the first
task's changes to it would need DevTools to open again."""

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

DEVTOOLS_PAGE_WITH_TEMPORARY_RESTRICTION = JS(r'''async function devtools_page_with_temporary_restriction() {
  // Expected request.getContent() for dummy.txt:
  const DUMMY_CONTENT = ["Dummy file content\n", "text/plain"];

  let lastRequest;
  browser.devtools.network.onRequestFinished.addListener(request => {
    if (request.request.url.includes("file_dummy.txt")) {
      browser.test.assertTrue(!lastRequest, "Should be only dummy request");
      lastRequest = request;
      // Sanity check that getContent works now.
      request.getContent().then(res => {
        browser.test.assertDeepEq(DUMMY_CONTENT, res, "getContent() for dummy");
        // Notify caller, which will restrict access and send a message to
        // continue with the "getContent_after_restrict" check below.
        browser.test.sendMessage("dummy_request_seen");
      });
    }
  });
  browser.test.onMessage.addListener(async msg => {
    if (msg === "getContent_after_restrict") {
      await browser.test.assertRejects(
        lastRequest.getContent(),
        "Response no longer available",
        "request.getContent() fails when access is restricted"
      );
    } else if (msg === "getContent_after_unrestrict") {
      browser.test.assertDeepEq(
        DUMMY_CONTENT,
        await lastRequest.getContent(),
        "request.getContent() succeeds after lifting restriction"
      );
    } else if (msg === "getContent_after_clear") {
      await browser.test.assertRejects(
        lastRequest.getContent(),
        "Response no longer available",
        "request.getContent() fails when resource is cleared"
      );
    }
    browser.test.sendMessage(`${msg}:done`);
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
        guards_for_extension_with_guards = {
            extension_with_guards.id: {
                'runtime_blocked_hosts': ['<all_urls>'],
                'runtime_allowed_hosts': [],
            },
        }
        head_devtools.set_enterprise_guards(self, guards_for_extension_with_guards)

        extension = self.load_devtools_extension(DEVTOOLS_PAGE_WITH_TEMPORARY_RESTRICTION)

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools-page-loaded')
        extension_with_guards.await_message('devtools-page-loaded')
        toolbox.wait_request_listener()

        # devtools_page_with_temporary_restriction checks the response body.
        dummy_url = f'http://example.com{DUMMY_PATH}'
        self.fetch_from_tab(tab, dummy_url)
        extension.await_message('dummy_request_seen')

        self.is_(self.har_urls(extension_with_guards), [],
                 'getHAR() has no entries when access is guarded')

        head_devtools.set_enterprise_guards(self, {})
        self.is_(self.har_urls(extension_with_guards), [dummy_url],
                 'getHAR() has the request after the guards are removed')

        head_devtools.set_enterprise_guards(self, guards_for_extension_with_guards)
        self.is_(self.har_urls(extension_with_guards), [],
                 'getHAR() has no entries when the guards are restored')

        head_devtools.set_enterprise_guards(self, {
            **guards_for_extension_with_guards,
            extension.id: {
                'runtime_blocked_hosts': ['http://example.com'],  # Domain of tab.
                'runtime_allowed_hosts': [],
            },
        })
        extension.send_message('getContent_after_restrict')
        extension.await_message('getContent_after_restrict:done')

        # Now verify that restoring the guards makes the data visible again...
        head_devtools.set_enterprise_guards(self, {})
        extension.send_message('getContent_after_unrestrict')
        extension.await_message('getContent_after_unrestrict:done')

        # ... but that clearing the underlying data triggers an expected error.
        toolbox.eval('Logs.NetworkLog.NetworkLog.instance().reset(true)')
        extension.send_message('getContent_after_clear')
        extension.await_message('getContent_after_clear:done')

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
        fetch_url = 'http://example.com/?from_allowed_frame'

        tab = self.open_tab(RESTRICTED_PAGE)
        extension = self.load_devtools_extension(DEVTOOLS_PAGE_REPORT_REQUESTS)

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools-page-loaded')
        toolbox.wait_request_listener()

        # The frame load is requested by the restricted document and hidden.
        frame = self.add_frame(tab, ALLOWED_PAGE)
        self.fetch_from_frame(tab, frame, fetch_url)

        self.is_(extension.await_message('requestFinished'), fetch_url,
                 'onRequestFinished fired for the request of the allowed frame')
        self.is_(self.har_urls(extension), [fetch_url],
                 'getHAR has only the request of the allowed frame')

        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)
