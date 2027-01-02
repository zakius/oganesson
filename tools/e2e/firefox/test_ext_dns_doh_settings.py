"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_dns_doh_settings.js.

Firefox's test sets and reads Gecko's DNS over HTTPS prefs. Here those that
have an equal in this browser are its secure DNS prefs in Local State, read
from chrome://local-state (preference()) and given in Firefox's form:

- network.trr.mode is dns_over_https.mode: "automatic" is 2 (doh-first),
  "secure" 3 (doh-only) and "off" 5. The pref at its default, with no user
  or add-on value, is Firefox's pref with no user value ("default").
  Chromium has no equal of Firefox's modes 1 and 4, so test_get_defaults
  leaves out those two rows.
- network.trr.uri is the template in dns_over_https.templates, which holds
  either templates separated by white space or Chromium's JSON form
  ({"servers": [{"template", "endpoints": [{"ips"}]}]}, net's
  DnsOverHttpsConfig); empty is no user value.
- network.trr.bootstrapAddr is the server's endpoint address in that JSON
  form, which Chromium connects to without resolving the server's name.
- network.trr.excluded-domains is the list that the browser keeps with the
  add-on's values (firefox_doh_settings.h): Chromium has no such setting of the
  user's.

The test's own Services.prefs.set*() while the browser runs is the user's
change in Settings (settingsPrivate, set_preference()). Chromium can't clear
a Local State pref while it runs, so clearTRRPrefs() quits the browser,
removes the secure DNS prefs from its Local State, and starts it again
(clear_trr_prefs()); in test_get_defaults the add-on unloads before that,
where Firefox clears first.

A locked pref is the DnsOverHttpsMode policy, which the browser reads as it
starts (harness.Browser.policies), so test_locked_prefs restarts it with the
policy and again without. Its add-on stays over the restarts, so that the
prefs are checked while it is still there, as in Firefox.

Left out, as this browser has no equal:
- the user's own network.trr.excluded-domains, which test_get_defaults parses
  and test_restore_prefs restores.
- doh-rollout.disable-heuristics: Chromium has no DoH rollout. All of
  test_rollout_heuristics_pref's checks are of that pref, so the task is left
  out.

Left out, as Gecko internals: network.dns.native-is-localhost (add_setup),
AddonTestUtils' start of Gecko's add-on manager and overrideCertDB(),
trr_test_setup()'s Gecko prefs, and Services.dns.currentTrrMode in
test_doh_lookup (the DNS service's state; the prefs are checked).

Firefox's extensions.webextOptionalPermissionPrompts turns its prompt off:
here the user allows the prompt that permissions.request() shows
(with_handling_user_input()). AddonManager's disable() is
management.setEnabled() from chrome://extensions (head.set_enabled()), and
its uninstall() is the add-on's unload. test_doh_lookup's excluded domain,
native.example.com, is localhost.localdomain, whose subdomains the system
resolves without a network. Its TRRServer is
DohServer, a local DoH server (RFC 8484) over HTTPS, and its http2-ca.pem
the browser's --ignore-certificate-errors.

The add-ons' code is Firefox's, as it is."""

import base64
import collections
import http.server
import json
import re
import socket
import ssl
import struct
import tempfile
import threading
import urllib.parse
from pathlib import Path

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_containers
from harness import wait_for
from test_browser_traffic import certificate

# Firefox's TRR_PREFS that this browser has an equal of.
MAPPED_PREFS = ('network.trr.mode', 'network.trr.uri', 'network.trr.bootstrapAddr',
                'network.trr.excluded-domains')

DEFAULT_VALUE = {
    'mode': 'default',
    'url': '',
    'bootstrapAddress': '',
    'excludedDomains': [],
}

# Chromium's dns_over_https.mode, as Firefox's network.trr.mode.
TRR_MODES = {'automatic': 2, 'secure': 3, 'off': 5}

DOH_SETTINGS_BACKGROUND = JS('''function dohSettingsBackground() {
  browser.test.onMessage.addListener(async (msg, arg) => {
    let api = browser.dns?.dohSettings;
    try {
      let result;
      switch (msg) {
        case "set":
          result = await api.set({ value: arg });
          break;
        case "get":
          result = await api.get({});
          break;
        case "clear":
          result = await api.clear({});
          break;
        case "listen":
          api.onChange.addListener(details => {
            browser.test.sendMessage("onChange", details);
          });
          result = true;
          break;
        case "hasAPI":
          result = !!browser.dns?.dohSettings;
          break;
        case "requestProxy":
          result = await browser.permissions.request({
            permissions: ["proxy"],
          });
          break;
        case "removeProxy":
          result = await browser.permissions.remove({
            permissions: ["proxy"],
          });
          break;
        case "resolve":
          result = await browser.dns.resolve(arg);
          break;
      }
      browser.test.sendMessage(`${msg}:done`, { result });
    } catch (e) {
      browser.test.sendMessage(`${msg}:done`, { error: e.message });
    }
  });
  browser.test.sendMessage("ready");
}''')


def doh_servers(templates):
    """The servers of dns_over_https.templates, as Chromium's
    DnsOverHttpsConfig::FromString() reads it: its JSON form, or templates
    separated by white space."""
    if templates.strip().startswith('{'):
        return json.loads(templates).get('servers', [])
    return [{'template': template} for template in templates.split()]


class DohServer:
    """head_trr.js' TRRServer: a DoH server (RFC 8484) over HTTPS on
    127.0.0.1, for `host`'s name, that answers the names given to
    register_doh_answers() and counts the queries for each name and type.
    Other names get an answer with no records."""

    TYPES = {1: 'A', 28: 'AAAA'}

    def __init__(self, host):
        self.answers = {}
        self.counts = collections.Counter()
        self.lock = threading.Lock()
        doh = self

        class Handler(http.server.BaseHTTPRequestHandler):

            def do_POST(self):
                self.reply(self.rfile.read(int(self.headers.get('Content-Length', 0))))

            def do_GET(self):
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                encoded = query.get('dns', [''])[0]
                self.reply(base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4)))

            def reply(self, message):
                body = doh.answer(message)
                self.send_response(200)
                self.send_header('Content-Type', 'application/dns-message')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        folder = Path(tempfile.mkdtemp(prefix='oganesson-doh-'))
        self.httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(*certificate(folder, host))
        self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def port(self):
        return self.httpd.server_address[1]

    def register_doh_answers(self, name, record_type, details):
        self.answers[(name, record_type)] = details['answers']

    def request_count(self, name, record_type):
        with self.lock:
            return self.counts[(name, record_type)]

    def answer(self, message):
        """The DNS response to the query `message`: its ID and question,
        and the registered records for the question's name and type."""
        offset = 12
        labels = []
        while message[offset]:
            length = message[offset]
            labels.append(message[offset + 1:offset + 1 + length].decode().lower())
            offset += 1 + length
        question_end = offset + 5
        (qtype,) = struct.unpack('!H', message[offset + 1:offset + 3])
        name = '.'.join(labels)
        record_type = self.TYPES.get(qtype, str(qtype))
        with self.lock:
            self.counts[(name, record_type)] += 1
        family = socket.AF_INET6 if record_type == 'AAAA' else socket.AF_INET
        records = b''
        answers = self.answers.get((name, record_type), [])
        for answer in answers:
            data = socket.inet_pton(family, answer['data'])
            # The name is a pointer to the question's, at offset 12.
            records += b'\xc0\x0c' + struct.pack('!HHIH', qtype, 1, answer['ttl'], len(data)) + data
        # QR, RD and RA; one question, the answers, no other records.
        header = message[:2] + struct.pack('!HHHHH', 0x8180, 1, len(answers), 0, 0)
        return header + message[12:question_end] + records

    def stop(self):
        self.httpd.shutdown()


class DnsDohSettingsTest(FirefoxTest):
    # test_doh_lookup's DoH server has a certificate of its own, which
    # Firefox's test trusts (http2-ca.pem).
    browser_args = (*FirefoxTest.browser_args, '--ignore-certificate-errors')
    # chrome://local-state is a debugging page, off by default.
    local_state = {'internal_only_uis_enabled': True}

    def read_local_state(self):
        """The browser's Local State prefs, as chrome://local-state shows
        them: each pref's dotted name is a path of keys, with its 'value'
        and 'metadata'."""
        page = self.browser.new_tab('chrome://local-state')
        try:
            text = wait_for(lambda: page.eval(
                "(t => t.startsWith('{') && t)"
                "(document.getElementById('content')?.textContent.trim() || '')"),
                what='Local State')
        finally:
            self.browser.close_target(page)
        return json.loads(text)

    def preference(self, name):
        """Firefox's pref `name`, of MAPPED_PREFS, in this browser's form:
        None when it has no user value (prefHasUserValue() is false)."""
        state = self.read_local_state()
        if name == 'network.trr.excluded-domains':
            kept = state['firefox_add_ons']['dns']['doh_state']['value']
            return ','.join(kept.get('excluded', [])) or None
        doh = state['dns_over_https']
        if name == 'network.trr.mode':
            if 'default' in doh['mode']['metadata']:
                return None
            return TRR_MODES.get(doh['mode']['value'], doh['mode']['value'])
        servers = doh_servers(doh['templates']['value'])
        if not servers:
            return None
        if name == 'network.trr.uri':
            return servers[0]['template']
        ips = [ip for endpoint in servers[0].get('endpoints', []) for ip in endpoint.get('ips', [])]
        return ips[0] if ips else None

    def set_preference(self, name, value):
        """Services.prefs.set*(name, value): the user's change in Settings."""
        if name == 'network.trr.mode':
            mode = {mode_value: mode for mode, mode_value in TRR_MODES.items()}[value]
            head_containers.set_pref(self, 'dns_over_https.mode', mode)
        elif name == 'network.trr.uri':
            head_containers.set_pref(self, 'dns_over_https.templates', value)
        else:
            raise AssertionError(f'Services.prefs.set({name}): no such setting in this browser')

    def clear_trr_prefs(self):
        """clearTRRPrefs(): the browser quits, its Local State loses the
        secure DNS prefs, and it starts again. Temporary add-ons go with the
        restart: the test unloads them first."""
        if all(self.preference(pref) is None for pref in MAPPED_PREFS):
            return
        self.browser.quit()
        path = self.browser.profile / 'Local State'
        state = json.loads(path.read_text())
        state.pop('dns_over_https', None)
        path.write_text(json.dumps(state))
        self.restart_browser()

    def check_prefs_unset(self, msg):
        for pref in MAPPED_PREFS:
            self.check(self.preference(pref) is None, f'{pref} is not set {msg}')

    def check_prefs(self, expected):
        for pref, value in expected.items():
            if pref not in MAPPED_PREFS:
                continue
            if value is None:
                self.check(self.preference(pref) is None, f'{pref} is not set')
            else:
                self.is_(self.preference(pref), value, f'{pref} has the expected value')

    def load_doh_extension(self, permissions=('dns', 'proxy'), optional_permissions=None,
                           incognito_override='spanning', use_addon_manager='temporary',
                           id=None):
        manifest = {'permissions': list(permissions)}
        if optional_permissions:
            manifest['optional_permissions'] = optional_permissions
        if id:
            manifest['browser_specific_settings'] = {'gecko': {'id': id}}
        # incognitoOverride "not_allowed" is the harness's default.
        if incognito_override == 'not_allowed':
            incognito_override = None
        return self.load_extension(
            background=DOH_SETTINGS_BACKGROUND,
            manifest=manifest,
            incognito_override=incognito_override,
            use_addon_manager=use_addon_manager)

    def start_extension(self, **options):
        extension = self.load_doh_extension(**options)
        extension.startup()
        extension.await_message('ready')
        return extension

    def call(self, extension, msg, arg=None):
        if arg is None:
            extension.send_message(msg)
        else:
            extension.send_message(msg, arg)
        return extension.await_message(f'{msg}:done')

    def with_handling_user_input(self, extension, msg):
        """withHandlingUserInput(extension, () => call(extension, msg)): the
        message reaches the background with a user gesture, and the user
        allows the prompt that the add-on's request shows."""
        page = self.browser.extension_background(extension.id)
        try:
            page.eval(f'globalThis.__fxtestDeliver && __fxtestDeliver({json.dumps([msg])})')
        finally:
            page.close()

        # The prompt ignores clicks for a moment after it shows (Chromium's
        # InputEventActivationProtector), so Allow is clicked until the
        # request settles.
        def answered():
            self.read_reports()
            if any(m and m[0] == f'{msg}:done' for m in extension.messages):
                return True
            buttons = [view for view in self.browser.views('MdTextButton', Text='Allow')
                       if view.visible]
            if buttons:
                self.browser.click_view(buttons[0])
            return False
        wait_for(answered, interval=0.5, what=f'{msg}:done')
        return extension.await_message(f'{msg}:done')

    def set_and_check(self, extension, value, expected_prefs, expected_value):
        reply = self.call(extension, 'set', value)
        self.is_(reply.get('error'), None, f'set({json.dumps(value)}) does not throw')
        self.is_(reply.get('result'), True, 'set returns true')
        self.check_prefs(expected_prefs)

        result = self.call(extension, 'get').get('result')
        self.is_(result['levelOfControl'], 'controlled_by_this_extension',
                 'The setting is controlled by this extension')
        self.is_(result['value'], {**DEFAULT_VALUE, **expected_value},
                 'get returns the expected value')

    def test_01_android(self):
        # Firefox's task runs only on Android.
        pass

    def test_02_get_defaults(self):
        extension = self.start_extension()
        result = self.call(extension, 'get').get('result')
        self.is_(result,
                 {'levelOfControl': 'controllable_by_this_extension', 'value': DEFAULT_VALUE},
                 'get reports the default configuration')

        # Firefox's rows 1 and 4 have no equal here; its 0 is the pref at
        # its default, as the browser starts.
        for pref_value, mode in [
            (None, 'default'),
            (2, 'doh-first'),
            (3, 'doh-only'),
            (5, 'off'),
        ]:
            if pref_value is not None:
                self.set_preference('network.trr.mode', pref_value)
            result = self.call(extension, 'get').get('result')
            self.is_(result['value']['mode'], mode, f'network.trr.mode={pref_value} is {mode}')

        extension.unload()
        self.clear_trr_prefs()

    def test_03_set(self):
        extension = self.start_extension()

        self.set_and_check(
            extension,
            {
                'mode': 'doh-only',
                'url': 'https://doh.example.com/dns-query',
                'bootstrapAddress': '127.0.0.1',
                'excludedDomains': ['a.example', 'B.Example'],
            },
            {
                'network.trr.mode': 3,
                'network.trr.uri': 'https://doh.example.com/dns-query',
                'network.trr.bootstrapAddr': '127.0.0.1',
                'network.trr.excluded-domains': 'a.example,b.example',
            },
            {
                'mode': 'doh-only',
                'url': 'https://doh.example.com/dns-query',
                'bootstrapAddress': '127.0.0.1',
                'excludedDomains': ['a.example', 'b.example'],
            })

        # Properties that are not passed revert to their default value.
        self.set_and_check(
            extension,
            {'mode': 'doh-first', 'url': 'https://doh.example.com:8443/q'},
            {
                'network.trr.mode': 2,
                'network.trr.uri': 'https://doh.example.com:8443/q',
                'network.trr.bootstrapAddr': None,
                'network.trr.excluded-domains': None,
            },
            {'mode': 'doh-first', 'url': 'https://doh.example.com:8443/q'})

        # "off" disables DoH explicitly, so that it isn't enabled by the rollout.
        self.set_and_check(
            extension,
            {'mode': 'off'},
            {'network.trr.mode': 5, 'network.trr.uri': None},
            {'mode': 'off'})

        self.set_and_check(
            extension,
            {'mode': 'doh-first', 'bootstrapAddress': '::1'},
            {'network.trr.mode': 2, 'network.trr.bootstrapAddr': '::1'},
            {'mode': 'doh-first', 'bootstrapAddress': '::1'})

        self.set_and_check(
            extension,
            {'mode': 'default', 'excludedDomains': ['a.example']},
            {
                'network.trr.mode': None,
                'network.trr.uri': None,
                'network.trr.excluded-domains': 'a.example',
            },
            {'excludedDomains': ['a.example']})

        result = self.call(extension, 'set', {
            'mode': 'default',
            'excludedDomains': ['a.example'],
        }).get('result')
        self.is_(result, True, 'Setting the same value again succeeds')

        result = self.call(extension, 'clear').get('result')
        self.is_(result, True, 'clear returns true')
        self.check_prefs_unset('after clear')

        result = self.call(extension, 'get').get('result')
        self.is_(result['levelOfControl'], 'controllable_by_this_extension',
                 'The setting is no longer controlled after clear')

        self.call(extension, 'set', {'mode': 'doh-only'})
        extension.unload()
        self.check_prefs_unset('after unload')

    def test_04_invalid_values(self):
        extension = self.start_extension()

        INVALID = [
            [{'mode': 'trr'}, r'Invalid enumeration value "trr"'],
            [{'mode': 2}, r'Expected string instead of 2'],
            [{'requestTimeout': 1000}, r'Unexpected property "requestTimeout"'],
            [{'url': 'http://doh.example.com/'}, r'url must use https'],
            [{'url': 'doh.example.com/dns-query'}, r'is not a valid url'],
            [{'url': 'https://'}, r'is not a valid url'],
            [{'bootstrapAddress': 'doh.example.com'}, r'is not a valid IP address'],
            [{'bootstrapAddress': '256.1.1.1'}, r'is not a valid IP address'],
            [{'bootstrapAddress': '127.0.0.1:53'}, r'is not a valid IP address'],
            [{'bootstrapAddress': '127.0.0.1.'}, r'is not a valid IP address'],
            [{'bootstrapAddress': '[::1]'}, r'is not a valid IP address'],
            [{'excludedDomains': 'a.example'}, r'Expected array instead of'],
            [{'excludedDomains': ['a.example,b.example']}, r'is not a valid domain'],
            [{'excludedDomains': ['a example']}, r'is not a valid domain'],
            [{'excludedDomains': ['']}, r'is not a valid domain'],
            [{'confirmationNS': 'skip'}, r'Unexpected property "confirmationNS"'],
            [{'url': 'https://doh.example.com/'}, r'url requires the doh-first'],
            [
                {'mode': 'default', 'url': 'https://doh.example.com/'},
                r'url requires the doh-first',
            ],
            [
                {'mode': 'off', 'url': 'https://doh.example.com/'},
                r'url requires the doh-first',
            ],
            [
                {'mode': 'default', 'bootstrapAddress': '127.0.0.1'},
                r'bootstrapAddress requires the doh-first',
            ],
            [
                {'mode': 'off', 'bootstrapAddress': '127.0.0.1'},
                r'bootstrapAddress requires the doh-first',
            ],
        ]

        for value, expected in INVALID:
            error = self.call(extension, 'set', value).get('error')
            self.check(isinstance(error, str) and re.search(expected, error),
                       f'set({json.dumps(value)}) rejects - Expected: {expected}, Actual: {error}')

        error = self.call(extension, 'set', 'doh-only').get('error')
        self.check(isinstance(error, str) and re.search(r'Expected object', error),
                   f'Non-object value rejects - Actual: {error}')

        self.check_prefs_unset('after invalid values')

        result = self.call(extension, 'get').get('result')
        self.is_(result['levelOfControl'], 'controllable_by_this_extension',
                 'Invalid values do not take control of the setting')

        extension.unload()

    def test_05_requires_private_browsing(self):
        extension = self.start_extension(incognito_override='not_allowed')

        error = self.call(extension, 'set', {'mode': 'doh-first'}).get('error')
        self.is_(error, 'dns.dohSettings requires private browsing permission.',
                 'set rejects without private browsing access')
        self.check_prefs_unset('without private browsing access')

        result = self.call(extension, 'get').get('result')
        self.is_(result['value'], DEFAULT_VALUE, 'get works without private access')

        extension.unload()

    def test_06_locked_prefs(self):
        self.browser.policies = {'DnsOverHttpsMode': 'automatic'}
        self.restart_browser()
        try:
            extension = self.start_extension(use_addon_manager='permanent')

            result = self.call(extension, 'get').get('result')
            self.is_(result['levelOfControl'], 'not_controllable',
                     'The setting is not controllable when a pref is locked')

            error = self.call(extension, 'set', {'mode': 'doh-only'}).get('error')
            self.is_(error, 'DNS over HTTPS settings are being managed by the Policies manager.',
                     'set rejects when a pref is locked')
        finally:
            self.browser.policies = {}
            self.restart_browser()
        extension.await_message('ready')
        self.check_prefs_unset('after locked set')
        extension.unload()

    def test_07_requires_proxy(self):
        extension = self.start_extension(permissions=['dns'])
        result = self.call(extension, 'hasAPI').get('result')
        self.is_(result, False, 'dns.dohSettings requires the proxy permission')
        extension.unload()

        extension = self.start_extension(permissions=['proxy'])
        result = self.call(extension, 'hasAPI').get('result')
        self.is_(result, False, 'dns.dohSettings requires the dns permission')
        extension.unload()

    def test_08_optional_proxy_permission(self):
        extension = self.start_extension(
            permissions=['dns'],
            optional_permissions=['proxy'],
            use_addon_manager='permanent')

        result = self.call(extension, 'hasAPI').get('result')
        self.is_(result, False, 'The API is not available before the request')

        result = self.with_handling_user_input(extension, 'requestProxy').get('result')
        self.is_(result, True, 'proxy permission granted')

        result = self.call(extension, 'hasAPI').get('result')
        self.is_(result, True, 'The API is available after the request')

        self.set_and_check(
            extension,
            {'mode': 'doh-only', 'url': 'https://doh.example.com/dns-query'},
            {
                'network.trr.mode': 3,
                'network.trr.uri': 'https://doh.example.com/dns-query',
            },
            {'mode': 'doh-only', 'url': 'https://doh.example.com/dns-query'})

        result = self.call(extension, 'removeProxy').get('result')
        self.is_(result, True, 'proxy permission removed')
        # Removal of the setting is not awaited by permissions.remove.
        wait_for(lambda: self.preference('network.trr.mode') is None,
                 what='the setting to be removed')
        self.check_prefs_unset('after removing the proxy permission')

        result = self.call(extension, 'hasAPI').get('result')
        self.is_(result, False, 'The API is gone after removing the permission')

        extension.unload()

    def test_09_restore_prefs(self):
        self.set_preference('network.trr.mode', 2)
        self.set_preference('network.trr.uri', 'https://user.example/dns')

        extension = self.start_extension()
        self.set_and_check(
            extension,
            {'mode': 'doh-only', 'url': 'https://doh.example.com/dns-query'},
            {
                'network.trr.mode': 3,
                'network.trr.uri': 'https://doh.example.com/dns-query',
                'network.trr.excluded-domains': None,
            },
            {'mode': 'doh-only', 'url': 'https://doh.example.com/dns-query'})
        extension.unload()

        self.check_prefs({
            'network.trr.mode': 2,
            'network.trr.uri': 'https://user.example/dns',
            'network.trr.bootstrapAddr': None,
        })
        self.clear_trr_prefs()

    def test_10_user_change_is_preserved(self):
        extension = self.start_extension()
        self.call(extension, 'set', {
            'mode': 'doh-only',
            'url': 'https://doh.example.com/dns-query',
        })

        # The user picks a different provider, e.g. from about:preferences.
        self.set_preference('network.trr.uri', 'https://user.example/')

        head.set_enabled(self, extension, False)
        self.check_prefs({
            'network.trr.mode': 3,
            'network.trr.uri': 'https://user.example/',
        })

        extension.unload()
        self.clear_trr_prefs()

    def test_11_precedence(self):
        extension1 = self.start_extension(id='doh1@tests.mozilla.org')
        extension2 = self.start_extension(id='doh2@tests.mozilla.org')

        self.call(extension1, 'set', {
            'mode': 'doh-first',
            'url': 'https://doh1.example/',
        })
        self.check_prefs({
            'network.trr.mode': 2,
            'network.trr.uri': 'https://doh1.example/',
        })

        self.call(extension2, 'listen')
        self.call(extension2, 'set', {
            'mode': 'doh-only',
            'url': 'https://doh2.example/',
        })
        changed = extension2.await_message('onChange')
        self.is_(changed['value']['url'], 'https://doh2.example/', 'onChange fired')
        self.check_prefs({
            'network.trr.mode': 3,
            'network.trr.uri': 'https://doh2.example/',
        })

        result = self.call(extension1, 'get').get('result')
        self.is_(result['levelOfControl'], 'controlled_by_other_extensions',
                 'The first extension lost control')

        result = self.call(extension1, 'set', {'mode': 'off'}).get('result')
        self.is_(result, False, 'set returns false if another extension is in control')
        self.check_prefs({'network.trr.mode': 3})

        extension2.unload()
        self.check_prefs({'network.trr.mode': 5, 'network.trr.uri': None})

        extension1.unload()
        self.check_prefs_unset('after unloading all extensions')

    def test_12_restart(self):
        extension = self.start_extension(
            id='doh-restart@tests.mozilla.org',
            use_addon_manager='permanent')
        self.call(extension, 'set', {
            'mode': 'doh-only',
            'url': 'https://doh.example.com/dns-query',
        })

        self.restart_browser()
        extension.await_message('ready')

        self.check_prefs({
            'network.trr.mode': 3,
            'network.trr.uri': 'https://doh.example.com/dns-query',
        })
        result = self.call(extension, 'get').get('result')
        self.is_(result['levelOfControl'], 'controlled_by_this_extension',
                 'The extension is still in control after a restart')

        extension.unload()
        self.check_prefs_unset('after uninstall')

    def test_13_doh_lookup(self):
        trr_server = DohServer('foo.example.com')
        try:
            trr_server.register_doh_answers('doh-ext.example.com', 'A', {
                'answers': [
                    {
                        'name': 'doh-ext.example.com',
                        'ttl': 55,
                        'type': 'A',
                        'flush': False,
                        'data': '3.3.3.3',
                    },
                ],
            })

            extension = self.start_extension()
            reply = self.call(extension, 'set', {
                'mode': 'doh-only',
                'url': f'https://foo.example.com:{trr_server.port()}/dns-query',
                'bootstrapAddress': '127.0.0.1',
                'excludedDomains': ['localhost.localdomain'],
            })
            self.is_(reply.get('error'), None, 'set does not throw')
            self.is_(reply.get('result'), True, 'set returns true')

            result = self.call(extension, 'resolve', 'doh-ext.example.com').get('result')
            self.is_(result, {'addresses': ['3.3.3.3'], 'isTRR': True},
                     'The name is resolved through the configured DoH server')
            self.is_(trr_server.request_count('doh-ext.example.com', 'A'), 1,
                     'The DoH server received the query')

            result = self.call(extension, 'resolve', 'sub.localhost.localdomain').get('result')
            self.is_(result['isTRR'], False, 'Excluded domains use the native resolver')
            self.is_(trr_server.request_count('sub.localhost.localdomain', 'A'), 0,
                     'The DoH server did not receive the query for the excluded domain')

            extension.unload()
            self.check_prefs_unset('after unloading')
        finally:
            trr_server.stop()
