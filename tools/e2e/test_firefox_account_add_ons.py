"""What the add-ons that need an account do (dubna's webextensions/needs-account.json), which the
corpus runner can't check without one: a VPN's HTTPS proxy with a login, a password manager's
passkeys in place of the browser's, and the paste event it fills a field with. Each test does
what the add-ons' code does, against local servers."""

import base64
import http.server
import shutil
import socket
import ssl
import tempfile
import threading
import unittest
from pathlib import Path

from extension_test_utils import JS, FirefoxTest
from harness import Server, wait_for
from test_browser_traffic import certificate

HTML = {'Content-Type': 'text/html'}
LOGIN = 'Basic ' + base64.b64encode(b'puser:ppass').decode()


class HttpsProxy:
    """A proxy that speaks TLS with the browser, as those of VPN add-ons do. It answers 407 to a
    request without LOGIN, sends each CONNECT to `tunnel`, a local port, and answers the others
    itself. `requests` has the method, target and Proxy-Authorization of each."""

    def __init__(self, tls, tunnel):
        self.requests = []
        requests = self.requests

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def allowed(self):
                login = self.headers.get('Proxy-Authorization')
                requests.append((self.command, self.path, login))
                if login == LOGIN:
                    return True
                self.send_response(407)
                self.send_header('Proxy-Authenticate', 'Basic realm="vpn"')
                self.send_header('Content-Length', '0')
                self.end_headers()
                return False

            def do_GET(self):
                if self.allowed():
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/plain')
                    self.send_header('Content-Length', '7')
                    self.end_headers()
                    self.wfile.write(b'proxied')

            def do_CONNECT(self):
                if not self.allowed():
                    return
                self.send_response(200)
                self.end_headers()
                self.close_connection = True
                with socket.create_connection(('127.0.0.1', tunnel)) as server:
                    back = threading.Thread(target=self.copy, args=(server, self.connection))
                    back.start()
                    self.copy(self.connection, server)
                    back.join()

            @staticmethod
            def copy(source, target):
                try:
                    while data := source.recv(65536):
                        target.sendall(data)
                    target.shutdown(socket.SHUT_WR)
                except OSError:
                    pass

            def log_message(self, *args):
                pass

        self.httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.httpd.server_address[1]
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(*tls)
        self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()


class HttpsProxyTest(FirefoxTest):
    """NordVPN, Surfshark, Windscribe, Private Internet Access and PureVPN answer proxy.onRequest
    with an HTTPS proxy, and webRequest.onAuthRequired with its login."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-https-proxy-'))
        tls = certificate(cls.folder, 'proxy.test')
        cls.site = Server({'/page': (200, {'Content-Type': 'text/plain'}, b'tunnelled')}, tls=tls)
        cls.proxy = HttpsProxy(tls, cls.site.port)
        cls.browser_args = (*cls.browser_args, '--ignore-certificate-errors')
        cls.host_rules = ('MAP proxy.test 127.0.0.1',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.proxy.stop()
        cls.site.stop()
        shutil.rmtree(cls.folder)

    def test_login(self):
        extension = self.load_extension(
            manifest={'permissions': ['proxy', 'webRequest', 'webRequestBlocking', '<all_urls>']},
            background=JS('''port => {
              browser.proxy.onRequest.addListener(({url}) =>
                new URL(url).hostname.endsWith(".site.test")
                  ? {type: "https", host: "proxy.test", port, connectionIsolationKey: "vpn"}
                  : {type: "direct"}, {urls: ["<all_urls>"]});
              browser.webRequest.onAuthRequired.addListener(details => {
                browser.test.sendMessage("login", [details.isProxy, details.challenger.host]);
                return {authCredentials: {username: "puser", password: "ppass"}};
              }, {urls: ["<all_urls>"]}, ["blocking"]);
              browser.test.onMessage.addListener(async url => {
                const response = await fetch(url).catch(error => error);
                browser.test.sendMessage("text", response.text ? await response.text()
                                                               : String(response));
              });
              browser.test.sendMessage("ready");
            }''', str(self.proxy.port)))
        extension.startup()
        extension.await_message('ready')
        extension.send_message('https://tunnel.site.test/page')
        self.assertEqual(extension.await_message('text'), 'tunnelled')
        self.assertEqual(extension.await_message('login'), [True, 'proxy.test'])
        extension.send_message('http://plain.site.test/page')
        self.assertEqual(extension.await_message('text'), 'proxied')
        extension.unload()
        self.assertEqual(
            [request for request in self.proxy.requests if 'site.test' in request[1]],
            [('CONNECT', 'tunnel.site.test:443', None), ('CONNECT', 'tunnel.site.test:443', LOGIN),
             ('GET', 'http://plain.site.test/page', LOGIN)])


PASSKEY_PAGE = b'''<!doctype html><script>
  window.signIn = () => navigator.credentials.get({publicKey: {
    challenge: new Uint8Array([1, 2, 3]), rpId: "localhost"}})
    .then(c => [c.id, c instanceof PublicKeyCredential,
                [...new Uint8Array(c.response.signature)], c.response instanceof
                AuthenticatorAssertionResponse]);
  window.abort = () => {
    const controller = new AbortController();
    const result = navigator.credentials.get({publicKey: {challenge: new Uint8Array([9])},
                                              signal: controller.signal})
      .then(() => "resolved", error => error.name);
    controller.abort();
    return result;
  };
</script>'''
# The page's side of a password manager, as in Bitwarden: it puts its own function in place of
# the browser's, and asks the content script over a MessageChannel.
PASSKEY_PAGE_SCRIPT = '''
  navigator.credentials.get = async function addOnGet(options) {
    const {port1, port2} = new MessageChannel();
    const answer = new Promise(resolve => { port1.onmessage = e => resolve(e.data); });
    window.postMessage({sender: "add-on", challenge: options.publicKey.challenge},
                       location.origin, [port2]);
    options.signal?.addEventListener("abort", () => port1.postMessage("abort"));
    if (options.signal?.aborted) {
      port1.postMessage("abort");
    }
    const {id, signature, error} = await answer;
    if (error) {
      throw new DOMException("aborted", error);
    }
    const response = {signature: new Uint8Array(signature).buffer};
    Object.setPrototypeOf(response, AuthenticatorAssertionResponse.prototype);
    for (const [name, value] of Object.entries(response)) {
      Object.defineProperty(response, name, {value});
    }
    const credential = Object.create(PublicKeyCredential.prototype, {
      id: {value: id}, response: {value: response}});
    return credential;
  };
'''
PASSKEY_CONTENT = '''
  const script = document.createElement("script");
  script.src = browser.runtime.getURL("page.js");
  script.async = false;
  document.documentElement.prepend(script);
  addEventListener("message", ({source, origin, data, ports: [port]}) => {
    if (source !== window || origin !== location.origin || data.sender !== "add-on") {
      return;
    }
    let aborted = false;
    port.onmessage = ({data}) => {
      if (data === "abort") {
        aborted = true;
        port.postMessage({error: "AbortError"});
      }
    };
    browser.runtime.sendMessage({challenge: [...new Uint8Array(data.challenge.buffer
                                                               ?? data.challenge)]})
      .then(answer => aborted || port.postMessage(answer));
  });
'''


class PasskeyTest(FirefoxTest):
    """Bitwarden, LastPass, Okta, Sticky Password and Zoho Vault put their own functions in
    place of navigator.credentials' create() and get()."""

    # A secure context, which passkeys need.
    hosts = ('localhost',)
    routes = {'/': (200, HTML, PASSKEY_PAGE)}

    def test_add_on_answers_for_the_browser(self):
        extension = self.load_extension(
            manifest={'permissions': ['http://localhost/*'],
                      'web_accessible_resources': ['page.js'],
                      'content_scripts': [{'matches': ['http://localhost/*'], 'js': ['content.js'],
                                           'run_at': 'document_start'}]},
            background=JS('''() => {
              browser.runtime.onMessage.addListener(async ({challenge}) => {
                // Longer than the abort takes.
                await new Promise(resolve => setTimeout(resolve, 300));
                return {id: "passkey", signature: challenge.reverse()};
              });
            }'''),
            files={'content.js': PASSKEY_CONTENT, 'page.js': PASSKEY_PAGE_SCRIPT})
        extension.startup()
        page = self.open_tab('http://localhost/')
        wait_for(lambda: page.eval('navigator.credentials.get.name') == 'addOnGet',
                 what="the add-on's function")
        self.assertEqual(page.eval('window.signIn()'), ['passkey', True, [3, 2, 1], True])
        self.assertEqual(page.eval('window.abort()'), 'AbortError')
        self.browser.close_target(page)
        extension.unload()


PASTE_PAGE = b'''<!doctype html><input id="code"><script>
  window.pasted = [];
  const code = document.getElementById("code");
  for (const type of ["paste", "copy", "cut"]) {
    code.addEventListener(type, e => {
      const data = e.clipboardData;
      const got = [e.type, data?.getData("text/plain") ?? null, [...data?.types ?? []],
                   e.isTrusted];
      data?.setData("text/plain", "edited");
      window.pasted.push([...got, data?.getData("text/plain") ?? null]);
      e.preventDefault();
    });
  }
  // The page's own event, also when an add-on calls this.
  window.pagePaste = () => code.dispatchEvent(
    new ClipboardEvent("paste", {dataType: "text/plain", data: "page"}));
  // Ways to have an add-on make the page's event with no script of the page running: bound
  // functions have no frame.
  window.reads = [];
  const init = new Proxy({dataType: "text/plain", data: "page"},
                         {get(target, key) { reads.push(key); return target[key]; }});
  const make = Reflect.construct.bind(null, ClipboardEvent, ["paste", init], ClipboardEvent);
  const {call, apply} = Function.prototype;
  window.lures = {
    make, nested: make.bind(null), Bound: ClipboardEvent.bind(null, "paste", init),
    accessor: Object.defineProperty({}, "x", {get: make, set: make}),
    traps: new Proxy({}, {get: make, has: make}), proxied: new Proxy(make, {apply: make}),
    callable: Object.assign(make.bind(null), {viaCall: call, viaApply: apply}),
    date: Object.assign(new Date(0), {toISOString: make}),
    options: Object.defineProperty({}, "detail", {get: make}),
    init: Object.defineProperty({}, "bubbles", {get: make}),
  };
</script>'''


class PasteEventTest(FirefoxTest):
    """Firefox's ClipboardEvent() takes `data` and `dataType` (dubna#583). Dashlane, DeepL and
    Antidote make their paste event with them where there is cloneInto() or Firefox's user agent,
    and a site then reads the text from its clipboardData. Sites and Chrome extensions don't get
    this: test_firefox_add_ons_only.py.

    Every expected value is what Firefox 162 gives for the same page and add-on, but for the
    page's own event, whose clipboardData has the text in Firefox, and a `clipboardData` that the
    add-on gives, which Firefox ignores.

    The page's constructor makes Firefox's event only when the script itself calls it, in
    CallView() of firefox_membrane.cc. Without that hook test_data_and_data_type and
    test_clipboard_data fail for it."""

    hosts = ('example.com',)
    routes = {'/': (200, HTML, PASTE_PAGE)}

    def run_content_script(self, script, background=None):
        """What the function `script` returns in a content script of the page, and what the page's
        listeners got."""
        matches = ['http://example.com/*']
        extension = self.load_extension(
            manifest={'permissions': matches,
                      'content_scripts': [{'matches': matches, 'js': ['content.js']}]},
            background=background,
            files={'content.js': f'''(async () => {{
              browser.test.sendMessage("result", await ({script})());
            }})()'''})
        extension.startup()
        page = self.open_tab('http://example.com/')
        result = extension.await_message('result')
        pasted = page.eval('window.pasted')
        self.browser.close_target(page)
        extension.unload()
        return result, pasted

    def test_data_and_data_type(self):
        result, pasted = self.run_content_script('''() => {
          const code = document.getElementById("code");
          const options = {bubbles: true, cancelable: true, dataType: "text/plain"};
          const prevented = [];
          for (const type of ["paste", "copy", "cut"]) {
            // Dashlane's, with the page's constructor.
            prevented.push(!code.dispatchEvent(new window.ClipboardEvent.wrappedJSObject(
              type, cloneInto({...options, data: "123456"}, window))));
            // DeepL's, with the content script's own.
            prevented.push(!code.dispatchEvent(
              new ClipboardEvent(type, {...options, data: "654321"})));
          }
          return prevented;
        }''')
        self.assertEqual(result, [True] * 6)
        self.assertEqual(pasted, [[name, text, ['text/plain'], False, 'edited']
                                  for name in ('paste', 'copy', 'cut')
                                  for text in ('123456', '654321')])

    def test_page_s_own_event(self):
        """Its data stays out while an add-on's script calls it."""
        _, pasted = self.run_content_script('() => window.wrappedJSObject.pagePaste()')
        self.assertEqual(pasted, [['paste', None, [], False, None]])

    def check_lures(self, uses):
        """The page's own event is Chromium's, and doesn't read `data` or `dataType`, in each of
        `uses`, where an add-on's script uses the page's `lures`."""
        result, _ = self.run_content_script('''() => {
          const page = window.wrappedJSObject;
          const lures = page.lures;
          const uses = {%s};
          const result = {};
          for (const [name, use] of Object.entries(uses)) {
            const event = use();
            result[name] = [page.reads.splice(0).join(" "), event?.clipboardData ? "data" : null];
          }
          return result;
        }''' % ', '.join(f'{name}: () => {use}' for name, use in uses.items()))
        self.assertEqual(result, {name: ['bubbles cancelable composed clipboardData', None]
                                  for name in uses})

    def test_page_s_bound_functions(self):
        self.check_lures({
            'bound': 'lures.make()', 'nested': 'lures.nested()', 'constructor': 'new lures.Bound()',
            'getter': 'lures.accessor.x', 'setter': 'lures.accessor.x = 1',
            'getTrap': 'lures.traps.x', 'hasTrap': '"x" in lures.traps',
            'applyTrap': 'lures.proxied()'})

    def test_page_s_bound_functions_in_native_ones(self):
        """The script calls one of the browser's functions, which runs the page's bound one. The
        page's constructor makes Chromium's event here, whoever calls it, and since dubna#534 the
        membrane names the page as the caller too."""
        self.check_lures({
            'call': 'lures.make.call(null)', 'apply': 'lures.make.apply(null)',
            'callMethod': 'lures.callable.viaCall()', 'applyMethod': 'lures.callable.viaApply()',
            'toJSON': 'lures.date.toJSON()',
            'options': 'new page.CustomEvent("x", lures.options).detail',
            # The script's own call, which gives Firefox's event, reads the page's getter.
            'init': '(new page.ClipboardEvent("x", lures.init), null)'})

    def test_clipboard_data(self):
        result, _ = self.run_content_script('''() => {
          const show = data => data && [data.getData("text/plain"), [...data.types]];
          const options = {dataType: "text/plain", data: "x"};
          const made = {
            own: new ClipboardEvent("paste", options),
            page: new window.ClipboardEvent.wrappedJSObject("paste", cloneInto(options, window)),
          };
          const result = {};
          for (const [name, event] of Object.entries(made)) {
            const data = event.clipboardData;
            const before = show(data);
            data.setData("text/plain", "y");
            result[name] = [before, show(event.clipboardData), data === event.clipboardData,
                            data.effectAllowed, data.dropEffect, event.isTrusted];
          }
          return result;
        }''')
        expected = [['x', ['text/plain']], ['y', ['text/plain']], True, 'uninitialized', 'none',
                    False]
        self.assertEqual(result, {'own': expected, 'page': expected})

    def test_other_options(self):
        result, _ = self.run_content_script('''() => {
          const make = (...init) => {
            try {
              const data = new ClipboardEvent("paste", ...init).clipboardData;
              return [data.getData("text/plain"), [...data.types], data.getData("text/html")];
            } catch (error) {
              return error.name;
            }
          };
          const dataType = "text/plain";
          const clipboardData = new DataTransfer();
          clipboardData.setData("text/plain", "given");
          const thrower = name => ({get [name]() { throw new RangeError(); }});
          return {
            none: make(), null: make(null), empty: make({}), data: make({data: "x"}),
            dataType: make({dataType}), undefined: make({dataType, data: undefined}),
            nullData: make({dataType, data: null}), number: make({dataType, data: 5}),
            html: make({dataType: "text/html", data: "<b>"}),
            alias: make({dataType: "Text", data: "x"}),
            throws: make(Object.assign(thrower("data"), {dataType})),
            symbol: make({dataType, data: Symbol()}), primitive: make(5),
            undefinedType: make({dataType: undefined, data: "x"}),
            nullType: make({dataType: null, data: "x"}),
            symbolType: make({dataType: Symbol(), data: "x"}),
            throwsType: make(thrower("dataType")),
            clipboardData: make({clipboardData}), both: make({clipboardData, dataType, data: "x"}),
            invalidBoth: make({clipboardData: 5, dataType, data: "x"}),
            throwsBoth: make(Object.assign(thrower("clipboardData"), {dataType, data: "x"})),
          };
        }''')
        empty, plain = ['', [], ''], ['text/plain']
        self.assertEqual(result, {
            'none': empty, 'null': empty, 'empty': empty, 'data': empty,
            'dataType': ['', plain, ''], 'undefined': ['', plain, ''],
            'nullData': ['null', plain, ''], 'number': ['5', plain, ''],
            'html': ['', ['text/html'], '<b>'], 'alias': ['x', plain, ''], 'throws': 'RangeError',
            'symbol': 'TypeError', 'primitive': 'TypeError', 'undefinedType': empty,
            'nullType': ['', ['null'], ''], 'symbolType': 'TypeError', 'throwsType': 'RangeError',
            'clipboardData': ['given', plain, ''], 'both': ['x', plain, ''],
            'invalidBoth': ['x', plain, ''], 'throwsBoth': ['x', plain, '']})

    def test_members_read(self):
        """The constructor only gets the members, and in Firefox's order."""
        result, _ = self.run_content_script('''() => {
          const uses = [];
          const log = name => (target, key, ...rest) => {
            uses.push(name + " " + String(key));
            return Reflect[name](target, key, ...rest);
          };
          new ClipboardEvent("paste", new Proxy({dataType: "text/plain", data: "x"}, {
            get: log("get"), has: log("has"), ownKeys: log("ownKeys"),
            getOwnPropertyDescriptor: log("getOwnPropertyDescriptor")}));
          return uses;
        }''')
        self.assertEqual(result, ['get bubbles', 'get cancelable', 'get composed', 'get data',
                                  'get dataType'])

    def test_add_on_page(self):
        """DeepL's settings page makes one too."""
        result, _ = self.run_content_script(
            '() => browser.runtime.sendMessage("paste")',
            background=JS('''() => {
              browser.runtime.onMessage.addListener(async () => {
                const event = new ClipboardEvent("paste", {dataType: "text/plain", data: "x"});
                return [event.clipboardData.getData("text/plain"), event.isTrusted];
              });
            }'''))
        self.assertEqual(result, ['x', False])


if __name__ == '__main__':
    unittest.main()
