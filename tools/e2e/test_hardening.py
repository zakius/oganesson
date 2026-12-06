"""dubna's hardening opt-ins (dubna/src/chrome/browser/hardening), on the
Privacy page (hardening.ts): all off by default, and with each on the browser
behaves as the item says, after the Restart now its row offers.

What each one changes, seen from pages on a local server whose host names
the browser maps to it:
- site isolation: a frame from another origin of the same site runs in a
  process of its own (an iframe target), as only origin isolation does;
- partitioning: a resource cached by a request with credentials is fetched
  again by one without (Chrome already splits the cache and connections by
  top-level site; this adds the split by credentials, the code cache's and
  HTTP sign-ins');
- attack surface: no PaymentRequest (Helium already turns web payments off
  without the item) and motion sensors refused (without the
  item, Linux has none to read), secure-context APIs, so asked from a
  *.localhost page. Linux has no WebGPU adapter with or without the item, and
  the battery reads full and charging with or without it: Helium's Inox patch
  disable-battery-status-service does that;
- HTTPS: a subresource from an HSTS-preloaded host (.app) isn't upgraded
  (Certificate Transparency applies to public roots only, so no local test);
- JIT: a site's renderer runs without JIT, so it has no WebAssembly; it
  applies to the pages loaded after it changes, without a restart. A PDF
  still opens: its renderer runs without JIT anyway.

DynamicCodeTest checks seccomp-bpf's side: a renderer started with --jitless
can't make executable memory, so one whose V8 turns JIT back on crashes.
HardeningTest's renderers without JIT, a PDF's among them, never do.
"""

import json
import unittest

from harness import BrowserTest, Page, Server, wait_for
from test_firefox_sync import FIND
from test_gestures import PDF, tiny_pdf

HARDENING = f"({FIND})('settings-hardening')"
PAGE = (200, {'Content-Type': 'text/html'}, b'<!doctype html><title>page</title>')
CACHED = (200, {'Content-Type': 'text/plain', 'Cache-Control': 'max-age=3600'}, b'cached')
# A motion sensor's first reading, or the name of the error that stops it.
SENSOR = ("new Promise(r => { const s = new Accelerometer(); s.onerror = e => r(e.error.name);"
          " s.onreading = () => r('reading'); s.start(); })")
# One site, hardening-test.com, with two origins; and an HSTS-preloaded host.
HOSTS = '--host-resolver-rules=MAP *.hardening-test.com 127.0.0.1, MAP hsts.app 127.0.0.1'
# A navigation to http://a1.hardening-test.com would try https first, and the
# plain server may never answer that handshake.
NO_UPGRADES = '--disable-features=HttpsUpgrades'

# PaymentRequest is gone without hardening too: Helium's disable-payment-apis turns web payments
# off by default.
OFF = {'origin isolated': False, 'fetched per credentials': 1, 'payments': False,
       'sensors': 'NotReadableError', 'hsts subresource': 0, 'wasm': True, 'pdf pages': 1}
ON = {'origin isolated': True, 'fetched per credentials': 2, 'payments': False,
      'sensors': 'NotAllowedError', 'hsts subresource': 1, 'wasm': False, 'pdf pages': 1}


class HardeningTest(BrowserTest):
    browser_args = (HOSTS, NO_UPGRADES)

    @classmethod
    def setUpClass(cls):
        cls.server = Server({'/page.html': PAGE, '/cached.txt': CACHED, '/probe': PAGE,
                             '/doc.pdf': (200, {'Content-Type': 'application/pdf'}, tiny_pdf())})
        cls.round = 0
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()

    def url(self, host, path='/page.html'):
        return f'http://{host}:{self.server.port}{path}'

    def open(self, url):
        page = self.browser.new_tab(url)

        # The tab starts on about:blank, which is complete at once.
        def loaded():
            try:
                return page.eval('[location.href, document.readyState]') == [url, 'complete']
            except RuntimeError:  # the context of a document that went away
                return False
        wait_for(loaded, timeout=30, what=url)
        return page

    def privacy(self):
        page = self.browser.new_tab('chrome://settings/privacy')
        wait_for(lambda: page.eval(f'{HARDENING}?.items_?.length'), what='the hardening items')
        return page

    def items(self, page):
        return page.eval(f'{HARDENING}.items_.map(item => [item.title, item.on])')

    def restart_shown(self, page):
        return not page.eval(f"{HARDENING}.shadowRoot.querySelector('#restart').hidden")

    def observe(self):
        """What pages see, from hosts no page used before: each round a new
        renderer for each site, and new cache entries."""
        type(self).round += 1
        n = self.round
        self.server.requests.clear()
        seen = {}

        top = self.open(self.url(f'a{n}.hardening-test.com'))
        frame = self.url(f'b{n}.hardening-test.com')
        top.eval(f"new Promise(r => document.body.appendChild(Object.assign("
                 f"document.createElement('iframe'), {{src: {json.dumps(frame)}, onload: r}})))")
        targets = self.browser.browser_call('Target.getTargets')['targetInfos']
        seen['origin isolated'] = any(
            t['type'] == 'iframe' and t['url'] == frame for t in targets)
        seen['wasm'] = top.eval("typeof WebAssembly === 'object'")
        self.browser.close_target(top)

        secure = self.open(self.url(f's{n}.localhost'))
        seen['payments'] = secure.eval("typeof PaymentRequest === 'function'")
        seen['sensors'] = secure.eval(SENSOR)
        # The same resource, with credentials and without.
        cached = json.dumps(f'/cached.txt?{n}')
        for credentials in ('include', 'omit'):
            secure.eval(f"fetch({cached}, {{credentials: '{credentials}'}}).then(r => r.text())")
        seen['fetched per credentials'] = self.server.requests.count('/cached.txt')
        self.browser.close_target(secure)

        # Upgraded, it's a TLS handshake the plain server never answers.
        page = self.open(self.url('127.0.0.1'))
        page.eval(f"fetch({json.dumps(self.url('hsts.app', '/probe'))}, {{mode: 'no-cors'}})"
                  ".catch(() => {})")
        seen['hsts subresource'] = self.server.requests.count('/probe')
        self.browser.close_target(page)

        # A PDF's renderer always runs without JIT, so under seccomp-bpf's
        # rule; the viewer counts the pages once that renderer has read them.
        page = self.browser.new_tab(self.url(f'p{n}.hardening-test.com', '/doc.pdf'))
        viewer = Page(wait_for(lambda: next((t for t in self.browser.targets()
                                             if t['type'] == 'iframe'
                                             and t['url'].startswith(f'chrome-extension://{PDF}/')),
                                            None), what='the PDF viewer'))
        seen['pdf pages'] = wait_for(
            lambda: viewer.eval("document.getElementById('viewer')?.docLength_"),
            timeout=30, what='the PDF read')
        viewer.close()
        self.browser.close_target(page)
        self.assertNotIn('seccomp-bpf failure', self.browser.log_path.read_text(errors='replace'))
        return seen

    def test_1_off_by_default(self):
        page = self.privacy()
        self.assertEqual(self.items(page), [
            ['Isolate every site', False], ['Keep network data apart per site', False],
            ['Turn off rarely used web features', False], ['Stricter HTTPS', False],
            ['Run JavaScript without JIT', False]])
        self.assertFalse(self.restart_shown(page))
        self.browser.close_target(page)
        self.assertEqual(self.observe(), OFF)

    def test_2_on_after_restart(self):
        page = self.privacy()
        count = len(self.items(page))
        for i in range(count):
            page.eval(f"{HARDENING}.shadowRoot.querySelectorAll('cr-toggle')[{i}].click()")
            wait_for(lambda: self.items(page)[i][1], what=f'item {i} on')
        self.assertTrue(self.restart_shown(page))
        # The JIT takes effect at once, the rest after the restart.
        seen = self.observe()
        self.assertEqual(seen, {**OFF, 'wasm': False})

        page = self.privacy()
        page.eval(f"{HARDENING}.shadowRoot.querySelector('#restart cr-button').click()")
        self.browser.follow_relaunch()
        page = self.privacy()
        self.assertTrue(all(on for _, on in self.items(page)))
        self.assertFalse(self.restart_shown(page))
        self.browser.close_target(page)
        self.assertEqual(self.observe(), ON)

        page = self.open(self.url('gpu.localhost'))
        self.assertIs(page.eval('navigator.gpu ? navigator.gpu.requestAdapter()'
                                '.then(a => a !== null) : false'), False)
        self.browser.close_target(page)

    def test_3_off_again(self):
        page = self.privacy()
        for i in range(len(self.items(page))):
            page.eval(f"{HARDENING}.shadowRoot.querySelectorAll('cr-toggle')[{i}].click()")
            wait_for(lambda: not self.items(page)[i][1], what=f'item {i} off')
        page.eval(f"{HARDENING}.shadowRoot.querySelector('#restart cr-button').click()")
        self.browser.follow_relaunch()
        self.assertEqual(self.observe(), OFF)


class DynamicCodeTest(BrowserTest):
    # The renderer starts with --jitless on its command line, which
    # seccomp-bpf reads; V8 reads the --no-jitless after it and makes code.
    browser_args = ('--js-flags=--jitless,--no-jitless',)

    def test_renderer_without_jit_makes_no_code(self):
        self.browser.new_tab('about:blank#jit')
        wait_for(lambda: 'seccomp-bpf failure' in self.browser.log_path.read_text(errors='replace'),
                 timeout=30, what="seccomp-bpf's crash")
        # The crashes are what this test expects.
        self.browser.new_fatal_lines()


if __name__ == '__main__':
    unittest.main()
