"""A web page, a server's redirect and the user reach a Firefox add-on's files
at the moz-extension: address that the add-on gives out (dubna's
url/firefox_url.h).

That address is another name for chrome-extension://<ID>/, so nearly every test
here compares the two: each route, for a public file, one that isn't, an ID
that isn't installed, a Chrome extension and a disabled add-on, must give a page
the same result for both, down to what the page can see of a failure."""

import itertools
import json
import re
import tempfile
import unittest
import urllib.parse
from pathlib import Path

from extension_test_utils import FirefoxTest
from firefox.head_dnr import serve_every_method
from harness import Page, Server, wait_for
from test_browser_traffic import certificate

UNKNOWN = 'abcdefghijklmnopabcdefghijklmnop'
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="7" height="7"></svg>'
# The same files under a public and a private name. style.css and page.html
# load a file beside them by a relative address.
FILES = {
    '%s.js': 'globalThis.%s = true;',
    '%s.mjs': 'export default "module";',
    '%s.css': '#styled { width: 7px; }',
    '%s.svg': SVG.decode(),
    '%s.html': '<!DOCTYPE html><title>add-on page</title><script src="frame.js"></script>',
}
# In the web page that opens it, the end of what an earlier frame says.
LAST = b'<!DOCTYPE html><script>parent.postMessage("last", "*")</script>'
FRAME_JS = '(opener || parent).postMessage("loaded", "*"); top.document;'
MANIFEST = {'manifest_version': 2, 'name': 'Addresses', 'version': '1.0',
            'web_accessible_resources': ['public.*']}

# Each route loads `url` and tells what came of it. Run in the page itself.
PROBES = r'''
const add = (tag, attributes, parent = document.body) => new Promise(resolve => {
  const element = document.createElement(tag);
  element.onload = () => resolve(['load', element]);
  element.onerror = event => resolve(['error', element]);
  Object.assign(element, attributes);
  parent.append(element);
});
const pause = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds, 'nothing'));
const said = () => new Promise(
  resolve => addEventListener('message', event => resolve(event.data), {once: true}));
// What the frames of this page have said once one that starts now has spoken.
// A frame's page speaks before the frame's load event, so nothing of a frame
// that has loaded is still to come then.
const heard = [];
addEventListener('message', event => heard.push(event.data));
const allSaid = async () => {
  const last = document.createElement('iframe');
  last.src = '/last';
  document.body.append(last);
  while (!heard.includes('last')) await said();
  last.remove();
  return heard.splice(0).filter(message => message != 'last').sort();
};
const frame = async (attributes, tag = 'iframe') => {
  heard.length = 0;
  const element = document.createElement(tag);
  const loaded = new Promise(resolve => {
    element.onload = element.onerror = event => resolve(event.type);
  });
  document.body.append(Object.assign(element, attributes));
  // A frame at an address that no browser knows fires nothing.
  const known = /^(http|(moz|chrome)-extension:\/\/[a-p]{32}\/)/.test(attributes.src || attributes.data);
  const event = await (known ? loaded : Promise.race([loaded, pause(1500)]));
  let access;
  try { access = String(element.contentWindow.location.href); } catch (error) { access = error.name; }
  const result = [event, (await allSaid()).join() || 'nothing', access];
  element.remove();
  return result;
};
const inWorker = (body, url) => new Promise(resolve => {
  const source = `const url = ${JSON.stringify(url)}; (async () => { ${body} })()
      .then(postMessage, error => postMessage(['threw', error.name]));`;
  const worker = new Worker(URL.createObjectURL(new Blob([source])));
  worker.onmessage = event => { worker.terminate(); resolve(event.data); };
});
const fetched = `
  const response = await fetch(url, options);
  return [response.type, response.status, response.redirected, response.url,
          (await response.text()).length > 0];`;
const fetchIt = new Function('url', 'options', `return (async () => { ${fetched} })()`);
const probes = {
  fetch: url => fetchIt(url),
  fetchNoCors: url => fetchIt(url, {mode: 'no-cors'}),
  fetchSameOrigin: url => fetchIt(url, {mode: 'same-origin'}),
  fetchManual: url => fetchIt(url, {redirect: 'manual'}),
  xhr: url => new Promise(resolve => {
    const xhr = new XMLHttpRequest();
    xhr.open('GET', url);
    xhr.onloadend = event => resolve([xhr.status, xhr.responseURL, xhr.responseText.length > 0]);
    xhr.send();
  }),
  image: async url => {
    const [event, image] = await add('img', {src: url.replace('.html', '.svg')});
    return [event, image.naturalWidth];
  },
  corsImage: async url =>
    (await add('img', {crossOrigin: 'anonymous', src: url.replace('.html', '.svg')}))[0],
  markupImage: url => {
    const message = said();
    document.createElement('div').innerHTML = `<img src="${url.replace('.html', '.svg')}"
      onload="postMessage('load')" onerror="postMessage('error')">`;
    return message;
  },
  script: async url => (await add('script', {src: url.replace('.html', '.js')}))[0],
  module: async url => (await import(url.replace('.html', '.mjs'))).default,
  stylesheet: async url => {
    const styled = document.body.appendChild(document.createElement('p'));
    styled.id = 'styled';
    const [event, link] =
        await add('link', {rel: 'stylesheet', href: url.replace('.html', '.css')});
    const width = getComputedStyle(styled).width === '7px';
    link.remove();
    styled.remove();
    return [event, width];
  },
  cssImport: async url => {
    const styled = document.body.appendChild(document.createElement('p'));
    styled.id = 'styled';
    const [event, style] =
        await add('style', {textContent: `@import "${url.replace('.html', '.css')}";`});
    const width = getComputedStyle(styled).width === '7px';
    style.remove();
    styled.remove();
    return [event, width];
  },
  preload: async url =>
    (await add('link', {rel: 'preload', as: 'image', href: url.replace('.html', '.svg')}))[0],
  iframe: url => frame({src: url}),
  sandboxedFrame: url => frame({sandbox: 'allow-scripts', src: url}),
  object: url => frame({type: 'text/html', data: url}, 'object'),
  embed: url => frame({type: 'text/html', src: url}, 'embed'),
  worker: url => {
    try {
      new Worker(url.replace('.html', '.js'));
      return 'started';
    } catch (error) {
      return error.name;
    }
  },
  fetchInWorker: url => inWorker(`const options = {}; ${fetched}`, url),
  importScripts: url =>
    inWorker('importScripts(url); return "ran";', url.replace('.html', '.js')),
  // Documents with an opaque origin of their own.
  dataFrame: url => {
    const message = said();
    add('iframe', {src: `data:text/html,<script>fetch(${JSON.stringify(url)}).then(
        response => parent.postMessage(response.type, '*'),
        error => parent.postMessage(error.name, '*'))<\/script>`});
    return message;
  },
  dataFrameInside: async url => {
    heard.length = 0;
    add('iframe', {src: `data:text/html,<script>onmessage = event => parent.postMessage(event.data, '*')<\/script>
        <iframe src=${JSON.stringify(url)} onload="parent.postMessage('load', '*')"></iframe>`});
    while (!heard.includes('load')) await said();
    return allSaid();
  },
  blobFrame: url => {
    const message = said();
    const page = `<img src=${JSON.stringify(url.replace('.html', '.svg'))}
        onload="parent.postMessage('load', '*')" onerror="parent.postMessage('error', '*')">`;
    add('iframe', {src: URL.createObjectURL(new Blob([page], {type: 'text/html'}))});
    return message;
  },
};
// What a page can see besides: the entries of its loads, and CSP's reports.
globalThis.probe = async (route, url) => {
  performance.clearResourceTimings();
  const reports = [];
  const report = event => reports.push([event.effectiveDirective, event.blockedURI]);
  document.addEventListener('securitypolicyviolation', report);
  let result;
  try { result = await probes[route](url); } catch (error) { result = ['threw', error.name, error.message]; }
  await pause(50);
  document.removeEventListener('securitypolicyviolation', report);
  const entries = performance.getEntriesByType('resource')
      .filter(entry => /extension/.test(entry.name))
      .map(entry => [entry.name, entry.initiatorType, entry.transferSize, entry.decodedBodySize,
                     entry.responseStatus, entry.redirectStart > 0, entry.nextHopProtocol]);
  return {result, reports, entries};
};
globalThis.routes = Object.keys(probes);
'''
PAGE = (f'<!DOCTYPE html><link rel="icon" href="data:,"><body><script>{PROBES}</script>').encode()
# How the add-on's public file looks when it loads.
LOADED = {
    'fetch': ['basic', 200, False, True], 'fetchNoCors': ['basic', 200, False, True],
    'xhr': [200, True], 'image': ['load', 7], 'corsImage': 'load', 'markupImage': 'load',
    'script': 'load', 'module': 'module', 'stylesheet': ['load', True],
    'cssImport': ['load', True], 'preload': 'load', 'iframe': ['load', 'loaded', 'SecurityError'],
    'sandboxedFrame': ['load', 'loaded', 'SecurityError'],
    'object': ['load', 'loaded', 'SecurityError'], 'embed': ['load', 'loaded', 'TypeError'],
    'fetchManual': ['basic', 200, False, True],
    'fetchInWorker': ['basic', 200, False, True], 'importScripts': 'ran',
    'dataFrame': 'basic', 'dataFrameInside': ['load', 'loaded'], 'blobFrame': 'load',
}
# What no page gets of any add-on's file, public or not.
REFUSED = {'fetchSameOrigin': ['threw', 'TypeError', 'Failed to fetch'], 'worker': 'SecurityError'}
TOP = '<!DOCTYPE html><link rel="icon" href="data:,"><title>web page</title>'


def redirect(headers):
    query = urllib.parse.parse_qs(urllib.parse.urlparse(headers['Path']).query)
    return 302, {'Location': query['to'][0], 'Access-Control-Allow-Origin': '*'}, b''


def without_addresses(value):
    """`value` without the addresses in it: what is left says whether the file
    loaded."""
    if not isinstance(value, list):
        return value
    return [item for item in value if not (isinstance(item, str) and ('://' in item or 'SCHEME' in item))]


class FirefoxAddOnURLsTest(FirefoxTest):
    hosts = ('example.com', 'example.org')
    routes = {'/page': (200, {'Content-Type': 'text/html'}, PAGE),
              '/csp': (200, {'Content-Type': 'text/html', 'Content-Security-Policy':
                             "default-src 'self' 'unsafe-inline' 'unsafe-eval' blob: data:; form-action 'self'"}, PAGE),
              '/coep': (200, {'Content-Type': 'text/html',
                              'Cross-Origin-Embedder-Policy': 'require-corp'}, PAGE),
              '/last': (200, {'Content-Type': 'text/html',
                              'Cross-Origin-Embedder-Policy': 'require-corp',
                              'Cross-Origin-Resource-Policy': 'cross-origin'}, LAST),
              '/plain': (200, {'Content-Type': 'text/html'}, TOP.encode()),
              '/redirect': redirect}

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.secure = Server(cls.routes, tls=certificate(Path(folder.name), 'secure.example'))
        cls.addClassCleanup(cls.secure.stop)
        cls.host_rules = (f'MAP secure.example 127.0.0.1:{cls.secure.port}',)
        cls.browser_args = (*cls.browser_args, '--ignore-certificate-errors')
        super().setUpClass()
        for server in (cls.server, cls.secure):
            serve_every_method(server)  # A route reads its query.

    def load(self, manifest=None, gecko=True):
        """Loads an add-on with a public and a private copy of FILES, and gives
        its ID; without `gecko`, a Chrome extension."""
        folder = self.browser.root / 'add-ons' / f'{self._testMethodName}-{len(self.ids)}'
        folder.mkdir(parents=True)
        manifest = {**MANIFEST, **(manifest or {})}
        if gecko:
            manifest['browser_specific_settings'] = {'gecko': {'id': f'{folder.name}@example.com'}}
        (folder / 'manifest.json').write_text(json.dumps(manifest))
        (folder / 'frame.js').write_text(FRAME_JS)
        for name in ('public', 'private'):
            for path, content in FILES.items():
                (folder / (path % name)).write_text(content.replace('%s', name))
        added = self.browser.pipe_call('Extensions.loadUnpacked', path=str(folder))['id']
        self.ids.append(added)
        return added

    def setUp(self):
        super().setUp()
        self.ids = []

    def tearDown(self):
        for added in self.ids:
            self.browser.pipe_call('Extensions.uninstall', id=added)
        super().tearDown()

    def disable(self, added):
        page = self.browser.new_tab('chrome://extensions')
        wait_for(lambda: page.eval('!!globalThis.chrome?.developerPrivate'), what='chrome://extensions')
        page.eval(f'chrome.management.setEnabled({json.dumps(added)}, false)')
        self.browser.close_target(page)

    def outcome(self, page, route, address):
        """What `route` shows a page at `address`, whose scheme, ID and
        file name are taken out."""
        found = page.eval(f'probe({json.dumps(route)}, {json.dumps(address)})')
        text = json.dumps(found, sort_keys=True)
        text = re.sub(r'(moz|chrome)-extension((://|%3A%2F%2F)[a-p]{32})?', 'SCHEME', text)
        return json.loads(re.sub('(public|private)', 'FILE', text))

    def compare(self, path, addresses, wrap=lambda address: address, routes=None,
                site='http://example.com'):
        """Every route from the page at `path` gives the same for the two
        schemes. Returns each one's result, by route and by name in `addresses`."""
        page = self.open_tab(site + path)
        found = {}
        for route in routes or page.eval('routes'):
            for name, rest in addresses.items():
                moz, chrome = (self.outcome(page, route, wrap(f'{scheme}-extension://{rest}'))
                               for scheme in ('moz', 'chrome'))
                with self.subTest(route=route, address=name):
                    self.assertEqual(moz, chrome)
                found[route, name] = moz
        self.browser.close_target(page)
        return found

    def check_only_public_loads(self, found, loaded, refused=REFUSED):
        for (route, name), outcome in found.items():
            with self.subTest(route=route, address=name):
                result = without_addresses(outcome['result'])
                if route in refused:
                    self.assertEqual(result, refused[route])
                elif name in ('public', "Chrome extension's public"):
                    self.assertEqual(result, loaded[route])
                else:
                    self.assertNotEqual(result, loaded[route], 'a file that no page may load')
        # A page can't tell these apart.
        for route in {route for route, _ in found}:
            for name in ('private', 'disabled', "Chrome extension's private"):
                if (route, name) in found:
                    with self.subTest(route=route, address=name, like='unknown'):
                        self.assertEqual(found[route, name], found[route, 'unknown'])

    def addresses(self):
        add_on, disabled, chrome = self.load(), self.load(), self.load(gecko=False)
        self.disable(disabled)
        return {'public': f'{add_on}/public.html', 'private': f'{add_on}/private.html',
                'unknown': f'{UNKNOWN}/private.html', 'disabled': f'{disabled}/public.html',
                "Chrome extension's public": f'{chrome}/public.html',
                "Chrome extension's private": f'{chrome}/private.html'}

    def test_page(self):
        found = self.compare('/page', self.addresses())
        self.check_only_public_loads(found, LOADED)

    def test_page_with_csp(self):
        # The page's own policy doesn't stop an add-on's file, in Firefox either.
        found = self.compare('/csp', self.addresses())
        self.check_only_public_loads(found, LOADED)

    def test_page_with_coep(self):
        found = self.compare('/coep', self.addresses())
        self.check_only_public_loads(found, LOADED)

    def test_disabled_icon_in_a_worker(self):
        # Chromium serves a disabled extension's icons apart from its other files.
        add_on = self.load({'icons': {'16': 'public.svg'}})
        self.disable(add_on)
        found = self.compare('/page', {'icon': f'{add_on}/public.svg', 'unknown': f'{UNKNOWN}/public.svg'},
                             routes=['fetchInWorker'])
        self.assertEqual(found['fetchInWorker', 'icon'], found['fetchInWorker', 'unknown'])

    def test_https_page(self):
        # An add-on's file isn't mixed content.
        found = self.compare('/page', self.addresses(), site='https://secure.example')
        self.check_only_public_loads(found, LOADED)

    def test_server_redirect(self):
        found = self.compare('/page', self.addresses(),
                             lambda address: 'http://example.org/redirect?to='
                             + urllib.parse.quote(address, safe=''))
        # A fetch() that followed a redirect says so.
        self.check_only_public_loads(found, {
            **LOADED, **dict.fromkeys(('fetch', 'fetchNoCors', 'fetchInWorker'), ['basic', 200, True, True])},
            {**REFUSED, 'fetchManual': REFUSED['fetchSameOrigin']})

    def test_response_url(self):
        # Firefox's own tests look at it (test_ext_redirects.js).
        add_on = self.load()
        page = self.open_tab('http://example.com/page')
        for scheme in ('moz', 'chrome'):
            address = f'{scheme}-extension://{add_on}/public.html'
            for url in (address, f'http://example.org/redirect?to={address}'):
                self.assertEqual(page.eval(f'fetch({json.dumps(url)}).then(response => response.url)'),
                                 f'moz-extension://{add_on}/public.html')

    def test_exact_host(self):
        add_on = self.load()
        page = self.open_tab('http://example.com/page')
        for host in (f'{add_on}:443', f'{add_on}:80', f'user@{add_on}', f'user:x@{add_on}',
                     f'{add_on}.', f'{add_on}.example.com', f'a{add_on}', add_on[:-1],
                     f'{add_on}%2f', f'{add_on}\\\\x', '', '*'):
            for route in ('fetch', 'image', 'iframe'):
                with self.subTest(host=host, route=route):
                    outcome = page.eval(f'probe("{route}", "moz-extension://{host}/public.html")')
                    self.assertNotEqual(without_addresses(outcome['result']), LOADED[route])

    def test_matches(self):
        add_on = self.load({'manifest_version': 3, 'web_accessible_resources': [
            {'resources': ['public.*'], 'matches': ['http://example.org/*']}]})
        addresses = {'public': f'{add_on}/public.html', 'unknown': f'{UNKNOWN}/public.html'}
        routes = ['fetch', 'xhr', 'image', 'script', 'stylesheet', 'iframe', 'fetchInWorker']
        found = self.compare('/page', addresses, routes=routes)
        for route in routes:
            self.assertEqual(found[route, 'public'], found[route, 'unknown'], route)
        page = self.open_tab('http://example.org/page')
        for route in routes:
            result = self.outcome(page, route, f'moz-extension://{add_on}/public.html')['result']
            self.assertEqual(without_addresses(result), LOADED[route], route)

    def test_incognito(self):
        # The add-on may not run in private windows, so its files aren't there.
        add_on = self.load()
        context = self.browser.pipe_call('Target.createBrowserContext')['browserContextId']
        target = self.browser.pipe_call('Target.createTarget', url='http://example.com/page',
                                        browserContextId=context)['targetId']
        page = Page(wait_for(lambda: next((t for t in self.browser.targets() if t['id'] == target), None),
                             what='the private tab'))
        wait_for(lambda: page.eval('!!globalThis.probe'), what='the page')
        for route in ('fetch', 'image', 'iframe', 'script'):
            moz, chrome, unknown = (
                self.outcome(page, route, address) for address in
                (f'moz-extension://{add_on}/public.html', f'chrome-extension://{add_on}/public.html',
                 f'moz-extension://{UNKNOWN}/public.html'))
            self.assertEqual(moz, chrome, route)
            self.assertEqual(moz, unknown, route)
        self.browser.pipe_call('Target.disposeBrowserContext', browserContextId=context)

    def test_chrome_extension_itself(self):
        # That a script can tell a Chrome browser by it stays true.
        chrome = self.load({'background': {'page': 'public.html'}}, gecko=False)
        page = self.browser.extension_background(chrome)
        self.assertFalse(page.eval(f'fetch("moz-extension://{chrome}/public.js").then(() => true, () => false)'))
        self.assertTrue(page.eval(f'fetch("chrome-extension://{chrome}/public.js").then(() => true, () => false)'))
        page.close()

    def test_chrome_extension_frames_and_navigations(self):
        chrome = self.load(gecko=False)
        folder = self.browser.root / 'add-ons' / f'{self._testMethodName}-0'
        (folder / 'sandboxed.html').write_text('<script src="sandboxed.js"></script>')
        (folder / 'sandboxed.js').write_text('''
          Promise.all(["moz", "chrome"].map(scheme =>
              fetch(`${scheme}-extension://${location.host}/public.js`).then(() => true, () => false)))
              .then(loads => parent.postMessage(loads, "*"));''')
        page = self.open_tab(f'chrome-extension://{chrome}/public.html')
        # The title of the page in each frame, once the last one has loaded.
        titles = page.eval(f'''new Promise(resolve => {{
          const frames = ["moz", "chrome"].map(scheme => {{
            const frame = document.createElement("iframe");
            frame.src = `${{scheme}}-extension://{chrome}/public.html`;
            return document.body.appendChild(frame);
          }});
          frames[1].onload = () => resolve(frames.map(frame => frame.contentDocument?.title));
        }})''')
        self.assertEqual(titles, ['', 'add-on page'])
        self.assertEqual(page.eval('''new Promise(resolve => {
          const frame = document.createElement("iframe");
          onmessage = event => { if (Array.isArray(event.data)) resolve(event.data); };
          frame.sandbox = "allow-scripts";
          frame.src = "sandboxed.html";
          document.body.append(frame);
        })'''), [False, True])
        # The page is still there when a frame that started later has loaded.
        self.assertEqual(page.eval(f'''new Promise(resolve => {{
          location.href = "moz-extension://{chrome}/private.html";
          const frame = document.createElement("iframe");
          frame.src = "public.html";
          frame.onload = () => resolve(location.pathname);
          document.body.append(frame);
        }})'''), '/public.html')
        page.eval(f'void setTimeout(() => location.href = "chrome-extension://{chrome}/private.html")')
        wait_for(lambda: page.eval('location.pathname') == '/private.html', what='the real address')

    # Navigations.

    def test_navigation_from_a_page(self):
        add_on = self.load()
        ways = {
            'location': 'location.href = url',
            'link': 'Object.assign(document.body.appendChild(document.createElement("a")), {href: url}).click()',
            'form': 'Object.assign(document.body.appendChild(document.createElement("form")), {action: url}).submit()',
            'refresh': 'document.head.append(Object.assign(document.createElement("meta"), '
                       '{httpEquiv: "refresh", content: `0;url=${url}`}))',
            'redirect': 'location.href = "/redirect?to=" + encodeURIComponent(url)',
        }
        for site, (name, way) in itertools.product(('http://example.com', 'https://secure.example'),
                                                   ways.items()):
            ends = {}
            for file in ('public', 'private'):
                for scheme in ('moz', 'chrome'):
                    page = self.open_tab(f'{site}/plain')
                    url = f'{scheme}-extension://{add_on}/{file}.html'
                    page.eval(f'void setTimeout(url => {{ {way} }}, 0, {json.dumps(url)})')
                    wait_for(lambda page=page: page.eval('document.title') != 'web page',
                             what=f'{name} to {url}')
                    ends[file, scheme] = (page.eval('document.title'), next(
                        t['url'] for t in self.browser.targets() if t['id'] == page.id),
                        page.eval('document.referrer'))
                    self.browser.close_target(page)
            with self.subTest(site=site, way=name):
                self.assertEqual(ends['public', 'moz'][:2],
                                 ('add-on page', f'chrome-extension://{add_on}/public.html'
                                  + ('?' if name == 'form' else '')))
                self.assertEqual(ends['public', 'moz'], ends['public', 'chrome'])
                self.assertNotEqual(ends['private', 'moz'][0], 'add-on page')
                self.assertEqual(ends['private', 'moz'], ends['private', 'chrome'])

    def test_new_window(self):
        add_on = self.load()
        for features in ('', 'noopener'):
            for file, loads in (('public', True), ('private', False)):
                page = self.open_tab('http://example.com/plain')
                before = {t['id'] for t in self.browser.targets()}
                page.eval(f'void window.open("moz-extension://{add_on}/{file}.html", "_blank", "{features}")')
                opened = wait_for(lambda: next((t for t in self.browser.targets()
                                                if t['type'] == 'page' and t['id'] not in before
                                                and t['url'] not in ('', 'about:blank')), None),
                                  what='the window')
                with self.subTest(features=features, file=file):
                    self.assertNotIn('moz-extension:', opened['url'])
                    tab = Page(opened)
                    title = wait_for(lambda: tab.eval('document.readyState == "complete" && '
                                                      '(document.title || "none")'), what='its title')
                    self.assertEqual(title == 'add-on page', loads, (title, opened['url']))
                self.browser.close_target(tab)
                self.browser.close_target(page)

    def test_navigation_by_the_user(self):
        # The user may open any page of an add-on.
        add_on = self.load()
        for file in ('public', 'private'):
            address = f'moz-extension://{add_on}/{file}.html'
            real = f'chrome-extension://{add_on}/{file}.html'

            def opened():
                return next((t for t in self.browser.targets() if t['url'] == real), None)

            tab = self.browser.new_tab(address)
            wait_for(opened, what=f'DevTools to open {address}')
            self.browser.close_target(tab)

            tab = self.browser.new_tab('about:blank')
            self.browser.key('ctrl+l')
            self.browser.xdotool('type', '--delay', '5', address)
            self.browser.key('Return')
            wait_for(opened, what=f'the typed {address}')
            wait_for(lambda: tab.eval('document.title') == 'add-on page', what='the page')
            self.browser.close_target(tab)

            bookmarks = self.browser.new_tab('chrome://bookmarks')
            wait_for(lambda: bookmarks.eval('!!globalThis.chrome?.bookmarkManagerPrivate'),
                     what='chrome://bookmarks')
            bookmarks.eval(f'''new Promise(done => chrome.bookmarks.create({{parentId: "1",
                title: "{file}", url: "{address}"}}, done)).then(node =>
                void chrome.bookmarkManagerPrivate.openInNewTab(node.id, {{active: true, split: false}}))''')
            target = wait_for(opened, what=f'the bookmark of {address}')
            self.browser.close_target(Page(target))
            self.browser.close_target(bookmarks)

    def test_debugger(self):
        # Page.navigate of an extension's debugger can't open another's page.
        add_on = self.load()
        chrome = self.load({'manifest_version': 3, 'web_accessible_resources': [],
                            'permissions': ['debugger'],
                            'background': {'service_worker': 'public.js'}}, gecko=False)
        worker = self.browser.extension_background(chrome)
        tab = self.open_tab('http://example.com/plain')
        answers = worker.eval(f'''(async () => {{
          const [{{id: targetId}}] = (await chrome.debugger.getTargets())
              .filter(target => target.url == "http://example.com/plain");
          await chrome.debugger.attach({{targetId}}, "1.3");
          const answers = [];
          for (const scheme of ["chrome", "moz"]) {{
            answers.push(await chrome.debugger.sendCommand({{targetId}}, "Page.navigate",
                {{url: `${{scheme}}-extension://{add_on}/private.html`}}).then(JSON.stringify, String));
          }}
          return answers;
        }})()''')
        self.assertIn('Not allowed', answers[0])
        self.assertEqual(answers[1], answers[0])
        self.assertEqual(tab.eval('document.title'), 'web page')
        worker.close()

    def test_download(self):
        # downloads.download() of another add-on's file.
        add_on = self.load()
        extension = self.load_extension(
            manifest={'permissions': ['downloads', '<all_urls>']},
            background='''
              browser.test.onMessage.addListener(url => browser.downloads.download({url}).then(
                () => browser.test.sendMessage("done", "started"),
                error => browser.test.sendMessage("done", error.message)));
              browser.downloads.onChanged.addListener(({state}) => {
                if (state) browser.test.sendMessage("state", state.current);
              });''')
        extension.startup()
        ends = {}
        for scheme in ('moz', 'chrome'):
            for file in ('public', 'private'):
                extension.send_message(f'{scheme}-extension://{add_on}/{file}.svg')
                ends[scheme, file] = extension.await_message('done')
                if ends[scheme, file] == 'started':
                    ends[scheme, file] = extension.await_message('state')
        self.assertEqual(ends['moz', 'public'], 'complete')
        for file in ('public', 'private'):
            self.assertEqual(ends['moz', file], ends['chrome', file], ends)
        extension.unload()

    def test_add_on_sees_its_address(self):
        # webRequest and webNavigation of a server's redirect to the add-on.
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', 'webRequestBlocking', 'webNavigation', '<all_urls>'],
                      'web_accessible_resources': ['public.html']},
            files={'public.html': '<!DOCTYPE html><title>add-on page</title>'},
            background='''
              browser.webRequest.onBeforeRedirect.addListener(
                ({redirectUrl}) => browser.test.sendMessage("redirect", redirectUrl),
                {urls: ["*://example.org/*"]});
              browser.webNavigation.onCommitted.addListener(({url}) => {
                if (url.includes("-extension:")) browser.test.sendMessage("commit", url);
              });''')
        extension.startup()
        address = f'moz-extension://{extension.id}/public.html'
        self.browser.close_target(self.open_tab(f'http://example.org/redirect?to={address}'))
        self.assertEqual(extension.await_message('redirect'), address)
        self.assertEqual(extension.await_message('commit'), address)
        extension.unload()


class FirefoxAddOnURLsRestartTest(FirefoxTest):
    prefs = {'session': {'restore_on_startup': 1}}

    def test_session_restore(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            files={'page.html': '<!DOCTYPE html><title>add-on page</title>'})
        extension.startup()
        address = f'moz-extension://{extension.id}/page.html'
        page = self.browser.new_tab(address)
        wait_for(lambda: page.eval('document.title') == 'add-on page', what='the page')
        self.restart_browser()
        page = self.browser.page(f'chrome-extension://{extension.id}/page.html')
        wait_for(lambda: page.eval('document.title') == 'add-on page', what='the page again')
        self.assertEqual(page.eval('location.href'), address)
        extension.unload()


if __name__ == '__main__':
    unittest.main()
