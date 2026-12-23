"""The bundled uBlock Origin gets what it gets in Firefox: the items of its
author's "uBlock Origin works best on Firefox"
(https://github.com/gorhill/uBlock/wiki/uBlock-Origin-works-best-on-Firefox),
in the order of zakius/dubna#90.

uBO turns most of them on only once it sees support, and says nothing when it
doesn't. So each item is checked twice: in uBO's own state, and in what
reaches the local servers. A test of blocking loads the same thing before the
filter is there, so it can't pass on a page that never loads anything.

The browser's only DNS is a local DNS over HTTPS server (DnsServer), so these
tests cover Secure DNS too, and see each name the browser asks for.
"""

import http.server
import itertools
import json
import shutil
import ssl
import struct
import tempfile
import threading
import time
import unittest
from pathlib import Path

from harness import UBO, BrowserTest, Page, Server, wait_for
from test_browser_traffic import certificate
from test_ubo_restart import HTML, PNG

A, CNAME = 1, 5
# An image the browser asks for again in each page and after each restart.
IMAGE = (200, {'Content-Type': 'image/png', 'Cache-Control': 'no-store'}, PNG)
EMPTY = (200, HTML, b'<!doctype html><title>empty</title>')
# The test hosts speak plain HTTP.
PLAIN_HTTP = {'https_only_mode_enabled': False, 'https_first_mode_incognito_enabled': False}
# How long a request that must not go out gets to do so.
QUIET = 5


def dns_name(name):
    return b''.join(bytes([len(label)]) + label.encode() for label in name.split('.')) + b'\0'


class DnsServer:
    """A local DNS over HTTPS server (RFC 8484). Every .test name is at
    127.0.0.1, or at its `addresses`, or an alias (CNAME) of the name
    `aliases` gives it. No other name exists. `queries` lists the names the
    browser asked for."""

    def __init__(self, aliases, addresses):
        self.aliases, self.addresses, self.queries = aliases, addresses, []
        answer = self.answer

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def do_POST(self):
                body = answer(self.rfile.read(int(self.headers['Content-Length'])))
                self.send_response(200)
                self.send_header('Content-Type', 'application/dns-message')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        folder = Path(tempfile.mkdtemp(prefix='oganesson-dns-'))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(*certificate(folder, 'dns.test'))
        shutil.rmtree(folder)
        self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def answer(self, query):
        labels, end = [], 12  # after the header
        while query[end]:
            labels.append(query[end + 1:end + 1 + query[end]].decode())
            end += 1 + query[end]
        kind, = struct.unpack_from('!H', query, end + 1)
        question = query[12:end + 5]
        name = '.'.join(labels).lower()
        self.queries.append(name)
        exists, records = name.endswith('.test'), []

        def add(owner, record_kind, data):
            records.append(dns_name(owner) + struct.pack('!HHIH', record_kind, 1, 60, len(data))
                           + data)
        if exists:
            if name in self.aliases:
                add(name, CNAME, dns_name(self.aliases[name]))
                name = self.aliases[name]
            if kind == A:
                for address in self.addresses.get(name, ['127.0.0.1']):
                    add(name, A, bytes(map(int, address.split('.'))))
        # A recursive resolver's answer: no error, or no such name.
        flags = 0x8180 if exists else 0x8183
        return (query[:2] + struct.pack('!5H', flags, 1, len(records), 0, 0) + question
                + b''.join(records))

    @property
    def local_state(self):
        return {'dns_over_https': {
            'mode': 'secure',
            'templates': f'https://127.0.0.1:{self.httpd.server_address[1]}/dns-query'}}

    def stop(self):
        self.httpd.shutdown()


class UboTest(BrowserTest):
    """A browser with uBO ready, the DNS server and a web server, which
    answers for every .test host."""

    wait_ubo = True
    prefs = PLAIN_HTTP
    routes = {}
    aliases = {}
    addresses = {}

    @classmethod
    def setUpClass(cls):
        cls.dns = DnsServer(cls.aliases, cls.addresses)
        cls.server = Server({'/empty': EMPTY, '/picture.png': IMAGE, **cls.routes})
        cls.local_state = cls.dns.local_state
        # For the DNS server's certificate.
        cls.browser_args = (*cls.browser_args, '--ignore-certificate-errors')
        cls.numbers = itertools.count()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        cls.dns.stop()

    def ubo(self, expression):
        """`expression` in uBO's background page."""
        page = self.browser.ubo_background()
        try:
            return page.eval(expression)
        finally:
            page.close()

    def add_filters(self, *filters):
        self.ubo(f'µBlock.appendUserFilters({json.dumps(chr(10).join(filters))})')

    def in_tab(self, url, expression):
        """`expression` in a new tab at `url`, which closes again: uBO
        remembers a tab's results for a few seconds."""
        page = self.browser.new_tab(url)
        try:
            page.wait_loaded(url)
            return page.eval(expression)
        finally:
            page.close()
            self.browser.close_target(page)

    def loads(self, host, page='first.test'):
        """Whether an image from `host` loads in a page of the host `page`."""
        image = self.server.url(f'/picture.png?{next(self.numbers)}', host)
        return self.in_tab(self.server.url('/empty', page), f'''new Promise(done => {{
            const image = new Image();
            image.onload = () => done(true);
            image.onerror = () => done(false);
            image.src = {json.dumps(image)};
        }})''')


class CnameTest(UboTest):
    """Item 1: a filter for a host also blocks the host's aliases."""

    aliases = {
        'alias.first.test': 'listed.test',
        'excepted.first.test': 'listed.test',
        'own.first.test': 'listed.first.test',
        'root.test': 'listed.test',
    }

    def test_1_ubo_uncloaks_with_its_default_settings(self):
        self.assertEqual(self.ubo('''[vAPI.net.canUncloakCnames, vAPI.net.cnameUncloakEnabled,
            vAPI.net.cnameIgnore1stParty, vAPI.net.cnameIgnoreExceptions,
            vAPI.net.cnameIgnoreRootDocument]'''), [True] * 5)

    def test_2_an_alias_of_a_blocked_host_is_blocked(self):
        for host in ('alias.first.test', 'plain.first.test'):
            self.assertTrue(self.loads(host), host)
        self.add_filters('||listed.test^', '||listed.first.test^',
                         '||excepted.first.test^', '@@||excepted.first.test^')
        self.assertFalse(self.loads('alias.first.test'))
        self.assertTrue(self.loads('plain.first.test'))

    def test_3_the_default_settings_leave_these_aliases_alone(self):
        # cnameIgnoreExceptions: an exception filter allows the blocked alias.
        self.assertTrue(self.loads('excepted.first.test'))
        # cnameIgnore1stParty: the alias of a host of the same site.
        self.assertTrue(self.loads('own.first.test'))
        # cnameIgnoreRootDocument: the page's own host is an alias.
        self.assertTrue(self.loads('root.test', page='root.test'))


class ProxyTest(UboTest):
    """Item 1: the proxy resolves the names of what goes through it, so uBO
    must not ask the browser's own DNS for them."""

    aliases = {'alias.first.test': 'listed.test'}

    @classmethod
    def setUpClass(cls):
        # The web server is the proxy: it answers for any host's address.
        cls.proxy = Server({'/empty': EMPTY, '/picture.png': IMAGE})
        cls.browser_args = (f'--proxy-server=http://127.0.0.1:{cls.proxy.port}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.proxy.stop()

    def test_a_proxied_host_is_not_resolved(self):
        self.add_filters('||listed.test^')
        self.assertTrue(self.loads('alias.first.test'))
        self.assertIn('/picture.png', self.proxy.requests)
        self.assertEqual([name for name in self.dns.queries if name.endswith('first.test')], [])


class IpAddressTest(UboTest):
    """Item 2: `ipaddress=` filters by the addresses a host resolves to."""

    addresses = {'both.test': ['127.0.0.1', '127.0.0.2']}

    def test_a_host_is_blocked_by_its_address(self):
        blocked = ('both.test', 'loopback.test', 'lan.test')
        for host in blocked:
            self.assertTrue(self.loads(host), host)
        self.add_filters('*$image,ipaddress=127.0.0.2',
                         '||loopback.test^$image,ipaddress=loopback',
                         '||lan.test^$image,ipaddress=lan',
                         '||other.test^$image,ipaddress=10.0.0.1')
        for host in blocked:
            self.assertFalse(self.loads(host), host)
        for host in ('plain.test', 'other.test'):
            self.assertTrue(self.loads(host), host)


class BodyFilteringTest(UboTest):
    """Items 3 and 4: uBO changes a response's body on its way to the page
    (dubna/patches/ublock-html-filtering.patch)."""

    routes = {
        '/scripts': (200, {'Content-Type': 'text/html; charset=windows-1250'},
                     '<!doctype html><title>zażółć</title>'
                     '<script>window.adcode = true</script>'
                     '<script>window.other = true</script>'.encode('cp1250')),
        '/data.json': (200, {'Content-Type': 'application/json', 'Cache-Control': 'no-store'},
                       b'{"kind": "ad"}'),
        '/other.json': (200, {'Content-Type': 'application/json', 'Cache-Control': 'no-store'},
                        b'{"kind": "ad"}'),
    }

    def html_filters(self):
        """How many HTML filters uBO has loaded."""
        return self.ubo('''import('/js/html-filtering.js')
            .then(module => module.default.getFilterCount())''')

    def test_1_ubo_can_filter_bodies(self):
        self.assertTrue(self.ubo('µBlock.canFilterResponseData'))
        # Lists have their HTML filters behind `!#if cap_html_filtering`.
        self.assertTrue(self.ubo("vAPI.webextFlavor.soup.has('html_filtering')"))
        # Those of the lists that uBO brings.
        self.assertGreater(self.html_filters(), 0)

    def test_2_an_html_filter_removes_a_script_before_it_runs(self):
        def ran():
            return self.in_tab(self.server.url('/scripts', 'first.test'),
                               '[document.title, window.adcode === true, window.other === true]')
        self.assertEqual(ran(), ['zażółć', True, True])
        self.add_filters('first.test##^script:has-text(adcode)')
        self.assertEqual(ran(), ['zażółć', False, True])

    def test_3_replace_changes_the_body_the_page_reads(self):
        def fetched(path):
            """The body, and whether it is the server's as it came: a filtered
            response has no Content-Length."""
            return self.in_tab(self.server.url('/empty', 'first.test'), f'''fetch('{path}')
                .then(async response => [await response.text(),
                                         response.headers.has('Content-Length')])''')
        self.assertEqual(fetched('/data.json'), ['{"kind": "ad"}', True])
        # Without the host, which the port follows.
        self.add_filters('/data.json$replace=/ad/xx/')
        self.assertEqual(fetched('/data.json'), ['{"kind": "xx"}', False])
        # A response that no filter is for keeps Chromium's path.
        self.assertEqual(fetched('/other.json'), ['{"kind": "ad"}', True])

    def test_4_lists_compiled_without_these_filters_are_compiled_again(self):
        """A profile from before uBO had them: its number for the compiled
        lists' format was 72."""
        filters = self.html_filters()
        self.ubo('''Promise.all([import('/js/assets.js'), import('/js/cachestorage.js')])
            .then(async ([assets, storage]) => {
                await assets.default.toCache('compiled/ublock-filters', '72\\n');
                await storage.default.set({compiledMagic: 72, selfieMagic: 72});
            })''')
        self.browser.quit()
        self.browser.start()
        self.assertGreaterEqual(self.html_filters(), filters)


@unittest.skip('zakius/dubna#407: a restored tab loads before uBO listens')
class LaunchTest(UboTest):
    """Item 5: at a browser launch, the restored tab's requests wait for uBO."""

    prefs = {**PLAIN_HTTP, 'session': {'restore_on_startup': 1}}
    routes = {
        '/page': (200, {**HTML, 'Cache-Control': 'no-store'},
                  b'<!doctype html><title>page</title>'
                  b'<img src="/blocked.png"><img src="/allowed.png">'),
        '/allowed.png': IMAGE,
        '/blocked.png': IMAGE,
    }

    def test_a_restored_tab_is_filtered_from_its_first_request(self):
        # uBO's "Suspend network activity until all filter lists are loaded"
        # is on by default where uBO can hold requests.
        self.assertEqual(self.ubo('''[vAPI.Net.canSuspend(),
            µBlock.userSettings.suspendUntilListsAreLoaded]'''), [True, True])
        self.browser.new_tab(self.server.url('/page')).close()
        wait_for(lambda: {'/allowed.png', '/blocked.png'} <= set(self.server.requests),
                 what="both images, as no filter blocks one yet")
        self.add_filters('/blocked.png$image')

        self.browser.quit()
        self.server.requests.clear()
        self.browser.start()
        wait_for(lambda: '/allowed.png' in self.server.requests, timeout=30,
                 what="the restored tab's allowed image")
        time.sleep(QUIET)
        self.assertNotIn('/blocked.png', self.server.requests)


class EarlyHintsServer:
    """A page whose 103 Early Hints response asks for a connection to `hint`,
    some time before the page itself comes."""

    def __init__(self, hint):
        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def do_GET(self):
                self.wfile.write(f'HTTP/1.1 103 Early Hints\r\nLink: <{hint}>; rel=preconnect'
                                 '\r\n\r\n'.encode())
                time.sleep(1)
                self.send_response(200)
                self.send_header('Content-Type', 'text/html')
                self.send_header('Content-Length', '0')
                self.end_headers()

            def log_message(self, *args):
                pass

        self.httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.url = f'http://127.0.0.1:{self.httpd.server_address[1]}/'
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()


class PrefetchingTest(UboTest):
    """Item 6: with uBO's "Disable pre-fetching", on by default, a page can't
    make the browser ask for anything ahead of time
    (dubna/patches/page-preloading.patch)."""

    # The browser's own setting allows it all, so only uBO's stops it.
    # <link rel=prerender> also needs third-party cookies allowed.
    prefs = {**PLAIN_HTTP, 'net': {'network_prediction_options': 0},
             'profile': {'cookie_controls_mode': 0}}
    # Early Hints are for HTTP/2 and later by default.
    browser_args = ('--enable-features=EnableEarlyHintsOnHttp11',)
    # The ways to hint at another host, seen in the DNS queries, and at a page
    # of the same one, seen in the requests: speculation rules for another
    # origin need HTTPS.
    HOSTS = {'dns-prefetch', 'preconnect', 'prefetch', 'prerender',
             'header-dns-prefetch', 'header-preconnect', 'header-prefetch', 'early-hints'}
    PATHS = {'rules-prefetch', 'rules-prerender'}

    def set_disabled(self, disabled):
        """uBO's "Disable pre-fetching", once the browser's setting follows."""
        self.ubo(f"µBlock.changeUserSettings('prefetchingDisabled', {json.dumps(disabled)})")
        wait_for(lambda: self.ubo('''new Promise(done =>
            chrome.privacy.network.networkPredictionEnabled.get({}, got => done(got.value)))
            ''') is not disabled, what='the browser setting to follow uBO')

    def hints_followed(self, name):
        """Opens a page, `name`, that hints in every way, and returns the ways
        that reached the network."""
        def url(way):
            return self.server.url('/hinted', f'{way}.{name}.test')
        for way in self.PATHS:
            self.server.routes[f'/{name}/{way}'] = EMPTY
        links = ''.join(f'<link rel="{way}" href="{url(way)}">'
                        for way in ('dns-prefetch', 'preconnect', 'prefetch', 'prerender'))
        rules = json.dumps({way.removeprefix('rules-'): [
            {'source': 'list', 'urls': [f'/{name}/{way}'], 'eagerness': 'immediate'}]
            for way in self.PATHS})
        self.server.routes[f'/{name}'] = (200, {
            **HTML,
            # A page may ask for DNS prefetching.
            'X-DNS-Prefetch-Control': 'on',
            'Link': [f'<{url("header-" + way)}>; rel={way}'
                     for way in ('dns-prefetch', 'preconnect', 'prefetch')],
        }, f'''<!doctype html><title>hints</title>{links}
            <link rel="preload" as="image" href="{url('preload')}">
            <script type="speculationrules">{rules}</script>'''.encode())
        early = EarlyHintsServer(url('early-hints'))
        self.addCleanup(early.stop)
        # Without attaching to the page: that turns prerendering off.
        for page in (early.url, self.server.url(f'/{name}')):
            self.browser.browser_call('Target.createTarget', url=page)
        # The page uses what it preloads, so Firefox's setting leaves preload
        # alone. It shows that the browser has read the page.
        wait_for(lambda: f'preload.{name}.test' in self.dns.queries, what='the preload')
        time.sleep(QUIET)
        return ({way for way in self.HOSTS if f'{way}.{name}.test' in self.dns.queries}
                | {way for way in self.PATHS if f'/{name}/{way}' in self.server.requests})

    def test_1_a_page_causes_no_request_ahead_of_time(self):
        self.assertTrue(self.ubo('µBlock.userSettings.prefetchingDisabled'))
        self.assertEqual(self.hints_followed('off'), set())

    def test_2_it_does_without_the_setting(self):
        self.set_disabled(False)
        self.assertEqual(self.hints_followed('on'), self.HOSTS | self.PATHS)

    def test_3_an_open_page_follows_a_change_of_the_setting(self):
        self.set_disabled(False)
        page = self.browser.new_tab(self.server.url('/empty'))
        self.addCleanup(page.close)
        page.wait_loaded('the page')

        def prefetch(path):
            self.server.routes[path] = EMPTY
            page.eval(f'''(() => {{
                const link = document.createElement('link');
                link.rel = 'prefetch';
                link.href = '{path}';
                document.head.append(link);
            }})()''')
        prefetch('/before')
        wait_for(lambda: '/before' in self.server.requests, what='the prefetch')
        self.set_disabled(True)
        time.sleep(1)  # until the page has it too
        prefetch('/after')
        time.sleep(QUIET)
        self.assertNotIn('/after', self.server.requests)


class WebAssemblyTest(UboTest):
    """Item 7: uBO matches with its WebAssembly code
    (dubna/patches/ublock-wasm.patch)."""

    def test_ubo_runs_its_webassembly(self):
        self.assertTrue(self.ubo('vAPI.canWASM'))
        # Two host name tries and the pattern trie. uBO doesn't wait for them.
        wait_for(lambda: self.ubo('''import('/js/static-net-filtering.js')
            .then(module => module.default.dump())''').count('WASM: enabled') == 3,
            what="WebAssembly in uBO's three tries")
        # With nothing to load it from, this is true only if it runs already.
        self.assertTrue(self.ubo('''import('/lib/publicsuffixlist/publicsuffixlist.js')
            .then(module => module.default.enableWASM())'''))

        # One filter for each kind of trie.
        for host in ('listed.test', 'www.pattern.test'):
            self.assertTrue(self.loads(host), host)
        self.add_filters('||listed.test^', '.pattern.test:')
        self.assertFalse(self.loads('listed.test'))
        self.assertFalse(self.loads('www.pattern.test'))
        self.assertTrue(self.loads('plain.test'))


@unittest.skip("zakius/dubna#90: a first incognito page loads before uBO's incognito instance filters")
class IncognitoTest(UboTest):
    """Item 8: uBO's incognito instance has an IndexedDB of its own, empty at
    first. It still filters its first page, with the lists the user has now,
    not the bundled ones, from the storage both instances share."""

    routes = {
        '/list.txt': (200, {'Content-Type': 'text/plain'},
                      b'! Title: test list\n/listed.png$image\n'),
        '/page': (200, {**HTML, 'Cache-Control': 'no-store'},
                  b'<!doctype html><title>page</title>'
                  b'<img src="/listed.png"><img src="/allowed.png">'),
        '/allowed.png': IMAGE,
        '/listed.png': IMAGE,
    }

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.list = cls.server.url('/list.txt')
        page = cls.browser.new_tab(cls.server.url('/page'))
        page.close()
        ubo = cls.browser.ubo_background()
        try:
            wait_for(lambda: '/listed.png' in cls.server.requests,
                     what='the image, as no filter blocks it yet')
            ubo.eval(f'''µBlock.applyFilterListSelection({{toImport: {json.dumps(cls.list)}}});
                µBlock.loadFilterLists()''')
            # uBO writes down which lists it has a few seconds later.
            compiled = json.dumps(f'compiled/{cls.list}')
            wait_for(lambda: ubo.eval(f'''import('/js/cachestorage.js')
                .then(module => module.default.get('assetCacheRegistry'))
                .then(bin => {compiled} in (bin?.assetCacheRegistry ?? {{}}))'''),
                timeout=30, what='uBO to keep the compiled list')
        finally:
            ubo.close()

    def incognito_ubo(self):
        """The background page of uBO's incognito instance, once it filters.
        It has the same address as the other one's."""
        def ready():
            for target in self.browser.targets():
                if target['url'] != f'chrome-extension://{UBO}/background.html':
                    continue
                page = Page(target)
                try:
                    if page.eval('chrome.extension.inIncognitoContext'
                                 ' && self.µBlock?.readyToFilter'):
                        return page
                except (OSError, RuntimeError, ConnectionError):
                    pass  # The page went away: uBO restarts on its first launch.
                page.close()
            return None
        return wait_for(ready, timeout=60, what="uBO's incognito instance")

    def check_first_page(self):
        wait_for(lambda: '/allowed.png' in self.server.requests, timeout=30,
                 what='the allowed image')
        time.sleep(QUIET)
        self.assertNotIn('/listed.png', self.server.requests)
        # The list came from the storage, not from its server again.
        self.assertNotIn('/list.txt', self.server.requests)
        ubo = self.incognito_ubo()
        try:
            self.assertTrue(ubo.eval(
                f'µBlock.selectedFilterLists.includes({json.dumps(self.list)})'))
            # uBO compresses what is large, such as its compiled lists.
            self.assertGreater(ubo.eval('''new Promise(done => chrome.storage.local.get(null, done))
                .then(bin => Object.values(bin).filter(value =>
                    typeof value === 'string' && value.startsWith('UOSC/lz4_')).length)'''), 0)
        finally:
            ubo.close()

    def test_1_an_incognito_window(self):
        self.server.requests.clear()
        self.ubo(f'''new Promise(done => chrome.windows.create(
            {{incognito: true, url: {json.dumps(self.server.url('/page'))}}}, () => done()))''')
        self.check_first_page()

    def test_2_a_launch_in_incognito(self):
        self.browser.quit()
        self.server.requests.clear()
        args = self.browser.args
        self.browser.args = [*args, '--incognito', self.server.url('/page')]
        self.addCleanup(setattr, self.browser, 'args', args)
        self.browser.start()
        self.check_first_page()


if __name__ == '__main__':
    unittest.main()
