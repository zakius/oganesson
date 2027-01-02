"""The global that a Firefox add-on's content scripts have (dubna#534,
`firefox_script_global.h`) and their `navigator` (dubna#582) are theirs alone: a
.crx extension's content scripts keep Chromium's, and a website sees no trace of
either.

The two .crx files, one of each manifest version, have a gecko key and come from
the Chrome Web Store's update server, so they count as Chrome's.
"""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from harness import BINARY, BrowserTest, Server, extension_id, wait_for
from test_webstore_updates import UPDATE_HOST, UPDATE_PATH, extension_id as key_id

PAGE = '''<!DOCTYPE html><title>page</title>
<div id="test"></div><form name="namedForm"></form>
<iframe name="namedFrame" src="frame.html"></iframe>
<iframe id="other" src="https://localhost:PORT/frame.html"></iframe>
<script>var pageVariable = 'page'; window.onPage = {};</script>'''
TRUSTED_TYPES = {'Content-Type': 'text/html',
                 'Content-Security-Policy': "require-trusted-types-for 'script'"}

# What a .crx extension's content script finds in its global.
CONTENT = r'''
var declared = 1;
const evaluate = code => {
  try {
    return String(window.eval(code));
  } catch (error) {
    return error.name;
  }
};
document.documentElement.setAttribute('found-' + chrome.runtime.id, JSON.stringify({
  'window is the global': window === globalThis && window === self && window === this,
  'its eval': window.eval === eval && window.eval === (0, globalThis.eval),
  'its Object': window.Object === Object && {} instanceof window.Object,
  'its Function': window.Function === Function,
  'its structuredClone': window.structuredClone === structuredClone,
  'eval': evaluate('1 + 1'),
  'eval of its own variable': evaluate('typeof declared'),
  "eval of the page's variable": evaluate('typeof pageVariable'),
  'eval of a trusted script': (() => {
    try {
      const policy = trustedTypes.createPolicy('content-' + chrome.runtime.id, {createScript: x => x});
      return String(window.eval(policy.createScript('2 + 2')));
    } catch (error) {
      return error.name;
    }
  })(),
  'clones are its own': structuredClone({a: 1}) instanceof Object &&
                        window.structuredClone({a: 1}) instanceof Object,
  'DOM objects are its own': document instanceof Object && new Blob([]) instanceof Object &&
                             structuredClone(new Blob([])) instanceof Object,
  'a variable is on window': window.declared,
  'interfaces are own properties': Object.hasOwn(globalThis, 'URL') &&
                                   Object.hasOwn(window, 'XMLHttpRequest'),
  'chrome': typeof window.chrome.runtime.id,
  'named element': window.test === document.getElementById('test') && test === window.test,
  'named form': window.namedForm === document.forms[0],
  'named frame': window.namedFrame === window[0] && typeof namedFrame,
  'frame document': document.querySelector('iframe').contentDocument?.title,
  "another origin's frame document": String(document.getElementById('other').contentDocument),
  'navigator': [/ Chrome\/\S+ Safari\/\S+$/.test(navigator.userAgent),
                navigator.appVersion === navigator.userAgent.slice('Mozilla/'.length),
                navigator.vendor, navigator.productSub, 'oscpu' in navigator,
                'buildID' in navigator, 'userAgentData' in navigator],
}));
'''
CRX = {
    'window is the global': True, 'its eval': True, 'its Object': True, 'its Function': True,
    'its structuredClone': True, 'eval': '2', 'eval of its own variable': 'number',
    "eval of the page's variable": 'undefined', 'eval of a trusted script': '4',
    'clones are its own': True, 'DOM objects are its own': True, 'a variable is on window': 1,
    'interfaces are own properties': True, 'chrome': 'string', 'named element': True,
    'named form': True, 'named frame': 'object', 'frame document': 'frame',
    "another origin's frame document": 'null',
    'navigator': [True, True, 'Google Inc.', '20030107', False, False, True]}
# Manifest V3 has no eval, for strings or trusted scripts.
CRX_V3 = {**CRX, **{name: 'EvalError' for name in CRX if name.startswith('eval')}}

# The Firefox add-on's content script uses all that its global adds.
FIREFOX_CONTENT = r'''
const found = {};
for (const [name, use] of Object.entries({
  eval: () => window.eval('1 + 1'),
  object: () => window.eval('({a: 1})') instanceof window.Object,
  function: () => new window.Function('return 1')(),
  clone: () => window.structuredClone({a: 1}).a,
  named: () => typeof window.test,
  trusted: () => window.eval(trustedTypes.createPolicy('add-on', {createScript: x => x})
                             .createScript('1 + 1')),
})) {
  try {
    found[name] = String(use());
  } catch (error) {
    found[name] = error.name;
  }
}
window.onContentScript = 1;
globalThis.onGlobal = 1;
document.documentElement.setAttribute('found-' + chrome.runtime.id, JSON.stringify(found));
'''

# What a website finds in its own global. In a task of its own: DevTools' evaluation
# may use eval whatever the page's policy says.
WEBSITE = r'''new Promise(resolve => setTimeout(() => resolve((() => {
  const evaluate = code => {
    try {
      return String(window.eval(code));
    } catch (error) {
      return `${error.constructor === EvalError || error.constructor === TypeError} ${error.message}`;
    }
  };
  const describe = object => Reflect.ownKeys(object).map(key => {
    const {value, get, set, ...flags} = Object.getOwnPropertyDescriptor(object, key);
    return [String(key), typeof value, typeof get, typeof set, Object.values(flags).join()].join(' ');
  }).sort();
  const policy = window.policy ??= trustedTypes.createPolicy('page', {createScript: x => x});
  return {
    global: window === globalThis && window === self && window === (function() { return this; })(),
    eval: [window.eval === eval, String(eval), evaluate('1 + 1'), evaluate('typeof pageVariable'),
           evaluate(policy.createScript('typeof pageVariable'))],
    object: [window.Object === Object, {} instanceof Object, document instanceof Object,
             window.Function === Function, (() => {}) instanceof Function],
    clone: [structuredClone({a: 1}) instanceof Object, structuredClone(new Blob([])) instanceof Object],
    named: [window.test === document.getElementById('test'), window.namedForm === document.forms[0],
            window.namedFrame === window[0]],
    frames: [document.querySelector('iframe').contentDocument?.title,
             String(document.getElementById('other').contentDocument)],
    extensionNames: ['cloneInto', 'exportFunction', 'createObjectIn', 'XPCNativeWrapper',
                     'wrappedJSObject', 'browser', 'content', 'onContentScript', 'onGlobal']
        .filter(name => name in window),
    window: describe(window),
    navigator: [navigator.userAgent, navigator.appVersion, navigator.vendor, navigator.productSub,
                navigator.userAgentData.brands.map(({brand}) => brand).join()],
    prototypes: [Object, Function, Navigator, Window, EventTarget, Node, Document, HTMLElement, Blob, TrustedScript]
        .map(each => describe(each).concat(describe(each.prototype))),
    chain: (() => {
      const names = [];
      for (let next = window; next; next = Object.getPrototypeOf(next)) {
        names.push(Object.prototype.toString.call(next), Reflect.ownKeys(next).length);
      }
      return names;
    })(),
  };
})())))'''


class ScriptGlobalsElsewhereTest(BrowserTest):

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-script-globals-'))
        cert, key = cls.folder / 'cert.pem', cls.folder / 'key.pem'
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                        '-subj', f'/CN={UPDATE_HOST}', '-addext', f'subjectAltName=DNS:{UPDATE_HOST}',
                        '-keyout', str(key), '-out', str(cert)], check=True, capture_output=True)
        routes = {}
        cls.server = Server(routes, tls=(str(cert), str(key)))
        page = PAGE.replace('PORT', str(cls.server.port)).encode()
        for path in ('/plain.html', '/crx.html', '/firefox.html'):
            routes[path] = (200, {'Content-Type': 'text/html'}, page)
            routes[path.replace('.', '-trusted.')] = (
                200, TRUSTED_TYPES, page)
        routes['/frame.html'] = (200, {'Content-Type': 'text/html'}, b'<title>frame</title>')

        cls.crx = {}
        for version in (2, 3):
            source = cls.extension(f'crx{version}', version, 'crx', CONTENT, {
                'update_url': f'https://{UPDATE_HOST}{UPDATE_PATH}{version}'})
            crx_key = cls.folder / f'crx{version}.pem'
            subprocess.run(['openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt',
                            'rsa_keygen_bits:2048', '-out', str(crx_key)], check=True,
                           capture_output=True)
            subprocess.run([str(BINARY), f'--pack-extension={source}',
                            f'--pack-extension-key={crx_key}', '--no-message-box',
                            f'--user-data-dir={cls.folder / "pack-profile"}'],
                           check=True, capture_output=True, timeout=60)
            cls.crx[version] = key_id(crx_key)
            update = (f'<?xml version="1.0" encoding="UTF-8"?>'
                      f'<gupdate xmlns="http://www.google.com/update2/response" protocol="2.0">'
                      f'<app appid="{cls.crx[version]}" status="ok"><updatecheck status="ok" '
                      f'version="1.0" codebase="https://{UPDATE_HOST}/crx{version}.crx"/></app>'
                      f'</gupdate>').encode()
            routes[f'{UPDATE_PATH}{version}'] = (200, {'Content-Type': 'text/xml'}, update)
            routes[f'/crx{version}.crx'] = (
                200, {'Content-Type': 'application/x-chrome-extension'},
                (cls.folder / f'crx{version}.crx').read_bytes())
        firefox = [cls.extension(f'firefox{version}', version, 'firefox', FIREFOX_CONTENT)
                   for version in (2, 3)]
        cls.firefox = [extension_id(folder) for folder in firefox]
        cls.browser_args = (f'--load-extension={",".join(map(str, firefox))}',
                            f'--host-resolver-rules=MAP {UPDATE_HOST} 127.0.0.1:{cls.server.port}',
                            '--ignore-certificate-errors')
        super().setUpClass()
        cls.browser.quit()
        external = cls.browser.profile / 'External Extensions'
        external.mkdir(exist_ok=True)
        for version, each in cls.crx.items():
            (external / f'{each}.json').write_text(json.dumps(
                {'external_update_url': f'https://{UPDATE_HOST}{UPDATE_PATH}{version}'}))
        cls.browser.start()
        for each in cls.crx.values():
            wait_for(lambda each=each: (cls.browser.profile / 'Default/Extensions' / each).is_dir(),
                     timeout=60, what='the .crx installed from the update server')

    @classmethod
    def extension(cls, name, version, page, content, manifest=None):
        folder = cls.folder / name
        folder.mkdir()
        (folder / 'manifest.json').write_text(json.dumps({
            'manifest_version': version, 'name': name, 'version': '1.0',
            'browser_specific_settings': {'gecko': {'id': f'{name}@example.com'}},
            'content_scripts': [{'matches': [f'https://127.0.0.1/{page}{kind}.html'
                                             for kind in ('', '-trusted')],
                                 'js': ['content.js']}],
            **(manifest or {})}))
        (folder / 'content.js').write_text(content)
        return folder

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        shutil.rmtree(cls.folder)

    def open(self, path, extensions=()):
        """A page that has loaded, and what each extension's content script found in it."""
        page = self.browser.new_tab(self.server.url(path))
        page.wait_loaded(path)
        return page, [json.loads(wait_for(
            lambda each=each: page.eval(f'document.documentElement.getAttribute("found-{each}")'),
            what=f"{each}'s content script")) for each in extensions]

    def test_crx_content_scripts(self):
        for path in ('/crx.html', '/crx-trusted.html'):
            _, found = self.open(path, self.crx.values())
            for version, each, expected in zip(self.crx, found, (CRX, CRX_V3)):
                with self.subTest(path=path, manifest_version=version):
                    self.assertEqual(each, expected)

    def test_websites(self):
        for kind, blocked in (('', False), ('-trusted', True)):
            plain = self.open(f'/plain{kind}.html')[0].eval(WEBSITE)
            self.assertEqual(plain['eval'][2] == '2', not blocked, plain['eval'])
            self.assertEqual(plain['eval'][4], 'string')
            self.assertEqual(plain['extensionNames'], [])
            self.assertTrue(all(plain['object'] + plain['clone'] + plain['named']), plain)
            self.assertEqual(plain['frames'], ['frame', 'null'])
            self.assertIn(' Chrome/', plain['navigator'][0])
            for name, extensions in (('crx', self.crx.values()), ('firefox', self.firefox)):
                with self.subTest(page=name + kind):
                    page, _ = self.open(f'/{name}{kind}.html', extensions)
                    self.assertEqual(page.eval(WEBSITE), plain)


if __name__ == '__main__':
    unittest.main()
