"""What the WebExtensions climb adds is Firefox add-ons' alone (dubna's
webextensions/README.md, "Firefox add-ons only"): a Chrome Web Store extension
that tells Chrome from Firefox by what it sees takes its Chrome path.

One probe runs in three extensions of the same files: a Chrome extension
(unpacked, without a gecko key), a Firefox add-on (unpacked, with one) and a
.crx with a gecko key from the Chrome Web Store's update server, which counts as
Chrome's. The probe covers each kind of mark in the schemas: a member, a
namespace, an argument, an enum value, a result property, and the features
that Firefox add-ons have in Manifest V2.
"""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from harness import BINARY, BrowserTest, Server, extension_id, wait_for
from test_webstore_updates import UPDATE_HOST, UPDATE_PATH, extension_id as key_id

PERMISSIONS = ['tabs', 'contextMenus', 'cookies', 'bookmarks', 'proxy', 'privacy', 'storage',
               'scripting', 'browserSettings', 'contextualIdentities', 'nativeMessaging',
               'search', 'history', 'notifications', 'sessions',
               'find', 'https://example.com/*', '<all_urls>',
               'webRequest', 'webRequestBlocking',
               'menus.overrideContext',
               'tabHide', 'dns', 'downloads', 'captivePortal', 'declarativeNetRequest']
MANIFEST = {'manifest_version': 2, 'name': 'Firefox add-ons only', 'version': '1.0',
            'background': {'scripts': ['probe.js']}, 'browser_action': {},
            'user_scripts': {}, 'permissions': PERMISSIONS, 'commands': {},
            'content_scripts': [{'matches': ['https://127.0.0.1/page.html'],
                                 'js': ['content.js']}],
            # sidebarAction is there for an add-on with a sidebar_action.
            'sidebar_action': {'default_panel': 'probe.js'}}
GECKO = {'browser_specific_settings': {'gecko': {'id': 'only@example.com'}}}
# Paths under chrome. that only a Firefox add-on has.
MEMBERS = ['runtime.getBrowserInfo', 'runtime.getContexts', 'runtime.getDocumentId',
           'runtime.getFrameId',
           'i18n.getPreferredSystemLanguages', 'search.get', 'search.search',
           'history.onTitleChanged', 'notifications.onShown', 'webRequest.filterResponseData',
           'webRequest.getSecurityInfo',
           'proxy.onRequest', 'proxy.onError', 'contextMenus.onShown', 'contextMenus.onHidden',
           'contextMenus.refresh', 'contextMenus.overrideContext',
           'contextMenus.ContextType.PASSWORD', 'contextMenus.ViewType',
           'browserAction.setBadgeTextColor', 'browserAction.getUserSettings',
           'browserAction.isEnabled', 'privacy.network.peerConnectionEnabled', 'theme', 'menus',
           'contentScripts', 'userScripts', 'storage.session', 'scripting', 'browserSettings',
           'contextualIdentities', 'contextualIdentities.setSiteAssociation',
           'contextualIdentities.querySiteAssociations', 'commands.update', 'commands.reset', 'commands.onChanged',
           'commands.openShortcutSettings', 'tabs.moveInSuccession',
           'sessions.forgetClosedTab', 'sessions.forgetClosedWindow', 'sessions.getTabValue',
           'sessions.getWindowValue', 'sessions.removeTabValue', 'sessions.removeWindowValue',
           'sessions.setTabValue', 'sessions.setWindowValue', 'tabs.captureTab', 'tabs.warmup',
           'tabs.print', 'tabs.printPreview', 'tabs.saveAsPDF', 'tabs.toggleReaderMode',
           'find', 'privacy.network.globalPrivacyControl', 'privacy.network.httpsOnlyMode',
           'privacy.network.tlsVersionRestriction', 'privacy.websites.cookieConfig',
           'privacy.websites.firstPartyIsolate', 'privacy.websites.resistFingerprinting',
           'privacy.websites.trackingProtectionMode',
           'tabs.hide', 'tabs.show', 'dns.dohSettings',
           'sidebarAction', 'captivePortal',
           'runtime.onPerformanceWarning', 'runtime.OnPerformanceWarningCategory',
           'declarativeNetRequest.MAX_NUMBER_OF_DISABLED_STATIC_RULES',
           'tabs.UpdatePropertyName', 'bookmarks.BookmarkTreeNodeType', 'extensionTypes', 'types',
           'webRequest.OnBeforeRequestOptions.REQUESTBODY', 'windows.WindowState.DOCKED',
           'declarativeNetRequest.ResourceType.JSON']
# Paths under chrome. that a Firefox add-on doesn't have, as in Firefox
# (firefox_members.cc). Add-ons tell the browsers apart by them.
CHROMIUM_MEMBERS = ['bookmarks.onImportBegan', 'csi', 'dom', 'downloads.acceptDanger',
                    'downloads.onDeterminingFilename', 'extension.sendRequest', 'loadTimes',
                    'management.getPermissionWarningsByManifest',
                    'notifications.getPermissionLevel', 'privacy.services.autofillEnabled',
                    'privacy.websites.topicsEnabled', 'proxy.onProxyError',
                    'runtime.getPackageDirectoryEntry', 'tabs.getAllInWindow', 'tabs.getSelected']
# Calls that throw in Chromium, as their first argument check does, and work for a Firefox
# add-on.
CALLS = {
    'contextMenus.create icons': "chrome.contextMenus.create({id: 'a', title: 'a', icons: {}})",
    'contextMenus.create password':
        "chrome.contextMenus.create({id: 'b', title: 'b', contexts: ['password']})",
    'browserAction.setTitle null': 'chrome.browserAction.setTitle({title: null})',
    'browserAction.setTitle windowId': "chrome.browserAction.setTitle({title: 'x', windowId: -2})",
    'runtime.setUninstallURL null': 'chrome.runtime.setUninstallURL(null)',
    'extension.getViews sidebar': "chrome.extension.getViews({type: 'sidebar'})",
    'cookies.getAll firstPartyDomain': 'chrome.cookies.getAll({firstPartyDomain: null})',
    'tabs.create openInReaderMode true':
        'chrome.tabs.create({openInReaderMode: true, active: false})',
    'tabs.create openInReaderMode false':
        'chrome.tabs.create({openInReaderMode: false, active: false})',
    'tabs.create discarded': "chrome.tabs.create({url: 'about:blank', discarded: true})",
    'tabs.update successorTabId': 'chrome.tabs.update({successorTabId: -1})',


    'tabs.captureVisibleTab resetScrollPosition':
        'chrome.tabs.captureVisibleTab({resetScrollPosition: true}, () => {})',
    'tabs.captureVisibleTab rect':
        'chrome.tabs.captureVisibleTab({rect: {x: -0.5, y: 0, width: 1, height: 1}}, () => {})',


    'tabs.discard several': 'chrome.tabs.discard([])',
    'tabs.onUpdated filter':
        "chrome.tabs.onUpdated.addListener(() => {}, {properties: ['status']})",
    'tabs.query hidden': 'chrome.tabs.query({hidden: false})',
    'tabs.query attention': 'chrome.tabs.query({attention: false})',
    'tabs.query camera': 'chrome.tabs.query({camera: false})',
    'tabs.query microphone': 'chrome.tabs.query({microphone: false})',
    'tabs.query screen': 'chrome.tabs.query({screen: false})',
    'windows.update titlePreface': "chrome.windows.update(-2, {titlePreface: ''})",
    'dns.resolve disable_trr': "chrome.dns.resolve('127.0.0.1', ['disable_trr'], () => {})",
    'downloads.search cookieStoreId':
        "chrome.downloads.search({cookieStoreId: 'firefox-default'}, () => {})",
    # The callback reads the error: this add-on has no access to private windows.
    'downloads.download incognito': """chrome.downloads.download(
        {url: 'https://example.com/', incognito: true}, () => chrome.runtime.lastError)""",
    # The Firefox add-on of this test has this ID, and is installed next to the Chrome extension.
    'runtime.sendMessage Gecko ID': """chrome.runtime.sendMessage(
        'only@example.com', 'x', () => chrome.runtime.lastError)""",
    'runtime.sendNativeMessage string':
        "chrome.runtime.sendNativeMessage('missing', 'x', () => chrome.runtime.lastError)",
    "proxy.settings Firefox's value": """chrome.proxy.settings.set(
        {value: {proxyType: 'none'}}, () => chrome.runtime.lastError)""",
    # No window has this ID, so nothing opens.
    'browserAction.openPopup windowId':
        'chrome.browserAction.openPopup({windowId: 2 ** 40}, () => chrome.runtime.lastError)',
}
# Result properties, globals and error texts that only a Firefox add-on gets.
RESULTS = {
    'Tab.cookieStoreId': "'cookieStoreId' in (await chrome.tabs.query({}))[0]",
    'Tab.successorTabId': "'successorTabId' in (await chrome.tabs.query({}))[0]",
    'Tab.isArticle': "'isArticle' in (await chrome.tabs.query({}))[0]",
    'Tab.isInReaderMode': "'isInReaderMode' in (await chrome.tabs.query({}))[0]",


    'Tab.hidden': "'hidden' in (await chrome.tabs.query({}))[0]",
    'Tab.attention': "'attention' in (await chrome.tabs.query({}))[0]",
    'Tab.sharingState': "'sharingState' in (await chrome.tabs.query({}))[0]",
    'Window.title': "'title' in (await chrome.windows.getAll())[0]",
    'Cookie.firstPartyDomain': """'firstPartyDomain' in await chrome.cookies.set(
        {url: 'https://example.com/', name: 'n', value: 'v'})""",
    'DNSRecord.isTRR': "'isTRR' in await chrome.dns.resolve('127.0.0.1')",
    'Port.error': "'error' in chrome.runtime.connect()",
    'postMessage() on a disconnected port': """(() => {
        const port = chrome.runtime.connect();
        port.disconnect();
        try {
          port.postMessage(1);
        } catch (error) {
          return error.message === 'Attempt to postMessage on disconnected port';
        }
    })()""",
    'No such native application': """await new Promise(resolve =>
        chrome.runtime.sendNativeMessage('missing', {}, () => resolve(
            chrome.runtime.lastError.message === 'No such native application missing')))""",
    'dump': "typeof dump === 'function'",
    'canvas.drawWindow': "'drawWindow' in CanvasRenderingContext2D.prototype",
    'dump in a worker': """await new Promise(resolve => {
        new Worker('worker.js').onmessage = event => resolve(event.data === 'function');
    })""",
    "Firefox's navigator.userAgent":
        "/; rv:\\d+\\.0\\) Gecko\\/\\S+ Firefox\\//.test(navigator.userAgent)",
    'Firefox location': "location.protocol === 'moz-extension:'",
    'Firefox document': "document.URL.startsWith('moz-extension://')",
    'Firefox runtime URL': "chrome.runtime.getURL('').startsWith('moz-extension://')",
    'Firefox origin': "origin.startsWith('moz-extension://')",
    'navigator.oscpu': "'oscpu' in navigator",
    'no navigator.userAgentData': "!('userAgentData' in navigator)",
    "ClipboardEvent's data": """new ClipboardEvent(
        'paste', {dataType: 'text/plain', data: 'x'}).clipboardData !== null""",
}
WORKER = 'postMessage(typeof dump);'
# Firefox's names for the page's own objects (test_firefox_page_objects.py).
PAGE_OBJECTS = ['cloneInto', 'exportFunction', 'createObjectIn', 'XPCNativeWrapper',
                'wrappedJSObject']
# What a script can see of ClipboardEvent's `data` and `dataType` (dubna#583): the event's text, how
# the constructor uses the object it gets, and the constructor itself.
PASTE = """(() => {
  const options = {dataType: 'text/plain', data: 'x'};
  const uses = [];
  const init = new Proxy(options, {
    get(target, key) { uses.push(String(key)); return target[key]; },
    has(target, key) { uses.push('in ' + String(key)); return key in target; },
    ownKeys(target) { uses.push('keys'); return Reflect.ownKeys(target); },
    getOwnPropertyDescriptor(target, key) {
      uses.push('descriptor ' + String(key));
      return Reflect.getOwnPropertyDescriptor(target, key);
    },
  });
  const event = new ClipboardEvent('paste', init);
  let error;
  try {
    new ClipboardEvent('paste', 5);
  } catch (e) {
    error = String(e);
  }
  return JSON.stringify({
    text: event.clipboardData && event.clipboardData.getData('text/plain'), uses, error,
    none: [new ClipboardEvent('paste'), new ClipboardEvent('paste', undefined),
           new ClipboardEvent('paste', null)].map(e => e.clipboardData && 'data'),
    length: ClipboardEvent.length, source: String(ClipboardEvent),
    members: [...Object.getOwnPropertyNames(ClipboardEvent),
              ...Object.getOwnPropertyNames(ClipboardEvent.prototype)].sort(),
    own: Object.getOwnPropertyNames(event)});
})()"""
CHROMIUM_PASTE = {
    'text': None, 'uses': ['bubbles', 'cancelable', 'composed', 'clipboardData'],
    'error': "TypeError: Failed to construct 'ClipboardEvent': The provided value is not of type "
             "'ClipboardEventInit'.",
    'none': [None] * 3, 'length': 1, 'source': 'function ClipboardEvent() { [native code] }',
    'members': ['clipboardData', 'constructor', 'length', 'name', 'prototype'],
    'own': ['isTrusted']}
# Tells the page which of Firefox's names this extension's content script has, whether it has dump()
# and drawWindow(), what it sees of ClipboardEvent, and the background its tab.
CONTENT = f"""
document.documentElement.setAttribute('paste-' + chrome.runtime.id, {PASTE});
document.documentElement.setAttribute('page-objects-' + chrome.runtime.id,
  {PAGE_OBJECTS}.filter(name => name in globalThis || name in document));
document.documentElement.setAttribute('draw-' + chrome.runtime.id,
                                      typeof CanvasRenderingContext2D.prototype.drawWindow);
document.documentElement.setAttribute('dump-' + chrome.runtime.id, typeof dump);
chrome.runtime.sendMessage('tab');
"""
# Written out as functions: an extension page's CSP has no eval.
PROBE = """
chrome.runtime.onMessage.addListener((message, sender) => {
  self.senderTab = Object.keys(sender.tab);
});
const calls = {%s};
const results = {%s};
self.probe = async () => {
  const result = {};
  for (const path of %s) {
    let object = chrome;
    result[path] = path.split('.').every(key => {
      const found = object != null && key in Object(object);
      object = found ? object[key] : undefined;
      return found;
    });
  }
  for (const [name, call] of Object.entries(calls)) {
    try {
      call();
      result[name] = 'ok';
    } catch (error) {
      result[name] = 'throws';
    }
  }
  for (const [name, read] of Object.entries(results)) {
    result[name] = await read();
  }
  return result;
};
""" % (', '.join(f'{json.dumps(name)}: () => {call}' for name, call in CALLS.items()),
       ', '.join(f'{json.dumps(name)}: async () => {expression}'
                 for name, expression in RESULTS.items()),
       json.dumps(MEMBERS + CHROMIUM_MEMBERS))
FIREFOX = {**{path: True for path in MEMBERS},
           **{path: False for path in CHROMIUM_MEMBERS},
           **{name: 'ok' for name in CALLS},
           **{name: True for name in RESULTS}}
CHROMIUM = {**{path: False for path in MEMBERS},
            **{path: True for path in CHROMIUM_MEMBERS},
            **{name: 'throws' for name in CALLS},
            **{name: False for name in RESULTS}}


class FirefoxAddOnsOnlyTest(BrowserTest):

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-only-'))
        cls.chrome, cls.firefox, packed = (cls.folder / name for name in
                                           ('chrome', 'firefox', 'packed'))
        for folder, manifest in ((cls.chrome, MANIFEST), (cls.firefox, {**MANIFEST, **GECKO}),
                                 (packed, {**MANIFEST, **GECKO,
                                           'update_url': f'https://{UPDATE_HOST}{UPDATE_PATH}'})):
            folder.mkdir()
            (folder / 'manifest.json').write_text(json.dumps(manifest))
            (folder / 'probe.js').write_text(PROBE)
            (folder / 'worker.js').write_text(WORKER)
            (folder / 'content.js').write_text(CONTENT)
        cert, key, packed_key = (cls.folder / name for name in
                                 ('cert.pem', 'key.pem', 'packed-key.pem'))
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                        '-subj', f'/CN={UPDATE_HOST}', '-addext', f'subjectAltName=DNS:{UPDATE_HOST}',
                        '-keyout', str(key), '-out', str(cert)], check=True, capture_output=True)
        subprocess.run(['openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt',
                        'rsa_keygen_bits:2048', '-out', str(packed_key)], check=True,
                       capture_output=True)
        subprocess.run([str(BINARY), f'--pack-extension={packed}',
                        f'--pack-extension-key={packed_key}', '--no-message-box',
                        f'--user-data-dir={cls.folder / "pack-profile"}'],
                       check=True, capture_output=True, timeout=60)
        cls.packed_id = key_id(packed_key)
        update = (f'<?xml version="1.0" encoding="UTF-8"?>'
                  f'<gupdate xmlns="http://www.google.com/update2/response" protocol="2.0">'
                  f'<app appid="{cls.packed_id}" status="ok"><updatecheck status="ok" '
                  f'version="1.0" codebase="https://{UPDATE_HOST}/packed.crx"/></app>'
                  f'</gupdate>').encode()
        cls.server = Server({UPDATE_PATH: (200, {'Content-Type': 'text/xml'}, update),
                             '/packed.crx': (200, {'Content-Type': 'application/x-chrome-extension'},
                                             (cls.folder / 'packed.crx').read_bytes()),
                             '/page.html': (200, {'Content-Type': 'text/html'}, b'<p>page</p>')},
                            tls=(str(cert), str(key)))
        cls.browser_args = (f'--load-extension={cls.chrome},{cls.firefox}',
                            f'--host-resolver-rules=MAP {UPDATE_HOST} 127.0.0.1:{cls.server.port}',
                            '--ignore-certificate-errors')
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        shutil.rmtree(cls.folder)

    def probe(self, extension):
        page = self.browser.extension_background(extension, timeout=30)
        wait_for(lambda: page.eval('typeof self.probe') == 'function', what='the probe')
        return page.eval('self.probe()')

    def test_firefox_add_on(self):
        self.assertEqual(self.probe(extension_id(self.firefox)), FIREFOX)

    def test_chrome_extension(self):
        self.assertEqual(self.probe(extension_id(self.chrome)), CHROMIUM)

    def test_content_script_and_web_page(self):
        page = self.browser.new_tab(self.server.url('/page.html'))
        for folder, expected in ((self.firefox, 'function'), (self.chrome, 'undefined')):
            attribute = json.dumps(f'dump-{extension_id(folder)}')
            # A page that is still loading can be without its root element.
            found = wait_for(lambda: page.eval(f'document.documentElement?.getAttribute({attribute})'),
                             what=f"{folder.name}'s content script")
            self.assertEqual(found, expected, folder.name)
            self.assertEqual(page.eval(f'document.documentElement.getAttribute({attribute.replace("dump-", "draw-")})'),
                             expected, folder.name)
        self.assertEqual(page.eval('typeof dump'), 'undefined')
        for api in ('chrome', 'browser'):
            self.assertEqual(page.eval(f'typeof window.{api}?.tabs?.create'), 'undefined')
            self.assertEqual(page.eval(f'typeof window.{api}?.contextualIdentities'), 'undefined')
        self.assertEqual(page.eval(f'''new Promise(resolve => {{
            const script = URL.createObjectURL(new Blob([{json.dumps(WORKER)}]));
            new Worker(script).onmessage = event => resolve(event.data);
        }})'''), 'undefined')

    def test_page_objects_in_a_web_page(self):
        page = self.browser.new_tab(self.server.url('/page.html'))
        for folder, expected in ((self.firefox, ','.join(PAGE_OBJECTS)), (self.chrome, '')):
            attribute = json.dumps(f'page-objects-{extension_id(folder)}')
            read = f'document.documentElement?.getAttribute({attribute})'
            # '' is an answer, and null is none yet.
            wait_for(lambda read=read: page.eval(f'typeof {read}') == 'string',
                     what=f"{folder.name}'s content script")
            self.assertEqual(page.eval(read), expected, folder.name)
        self.assertEqual(page.eval(f'{PAGE_OBJECTS}.filter(name => name in window)'), [])

    def paste_in_content_script(self, page, extension):
        attribute = json.dumps(f'paste-{extension}')
        return json.loads(wait_for(
            lambda: page.eval(f'document.documentElement?.getAttribute({attribute})'),
            what="the content script's ClipboardEvent"))

    def test_clipboard_event(self):
        page = self.browser.new_tab(self.server.url('/page.html'))
        self.assertEqual(
            self.paste_in_content_script(page, extension_id(self.firefox))['text'], 'x')
        self.assertEqual(
            self.paste_in_content_script(page, extension_id(self.chrome)), CHROMIUM_PASTE)
        self.assertEqual(json.loads(page.eval(PASTE)), CHROMIUM_PASTE)
        # The constructor of a frame that is gone.
        self.assertEqual(page.eval(f"""(() => {{
          const frame = document.createElement('iframe');
          document.documentElement.append(frame);
          const {{ClipboardEvent}} = frame.contentWindow;
          frame.remove();
          return {PASTE};
        }})()"""), page.eval(PASTE))

    def test_url_isolation(self):
        for folder in (self.firefox, self.chrome):
            own = extension_id(folder)
            other = extension_id(self.chrome if folder == self.firefox else self.firefox)
            page = self.browser.extension_background(own)
            try:
                for host in (other, own + '.example.com', own + '@example.com', own + ':443'):
                    self.assertFalse(page.eval(
                        f'fetch("moz-extension://{host}/probe.js").then(() => true, () => false)'))
                self.assertEqual(page.eval(
                    f'fetch("moz-extension://{own}/probe.js").then(r => r.ok, () => false)'),
                    folder == self.firefox)
                self.assertEqual(page.eval(
                    f'fetch("chrome-extension://{own}/probe.js").then(r => r.ok, () => false)'),
                    True)
            finally:
                page.close()

    def test_sender_tab(self):
        backgrounds = {folder: self.browser.extension_background(extension_id(folder), timeout=30)
                       for folder in (self.firefox, self.chrome)}
        self.browser.new_tab(self.server.url('/page.html'))
        for folder, background in backgrounds.items():
            keys = wait_for(lambda background=background: background.eval('self.senderTab'),
                            what=f"{folder.name}'s message")
            for key in ('cookieStoreId', 'isArticle', 'isInReaderMode'):
                self.assertEqual(key in keys, folder == self.firefox, (folder.name, key))

    def test_crx_with_a_gecko_key(self):
        self.browser.quit()
        folder = self.browser.profile / 'External Extensions'
        folder.mkdir(exist_ok=True)
        (folder / f'{self.packed_id}.json').write_text(json.dumps(
            {'external_update_url': f'https://{UPDATE_HOST}{UPDATE_PATH}'}))
        self.browser.start()
        wait_for(lambda: (self.browser.profile / 'Default/Extensions' / self.packed_id).is_dir(),
                 timeout=60, what='the .crx installed from the update server')
        self.assertEqual(self.probe(self.packed_id), CHROMIUM)
        page = self.browser.new_tab(self.server.url('/page.html'))
        self.assertEqual(self.paste_in_content_script(page, self.packed_id), CHROMIUM_PASTE)


if __name__ == '__main__':
    unittest.main()
