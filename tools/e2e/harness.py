"""End-to-end test harness: drives the real oganesson binary.

Each test class starts its own Xvfb display and a browser with a throwaway
profile and HOME, then talks to it over two DevTools protocols:

- Chrome DevTools (--remote-debugging-port) for pages, extension pages and
  their JavaScript state.
- UI DevTools (--enable-ui-devtools) for the browser's own views: toolbar
  buttons, the location bar, dialogs. It gives each view's class, properties
  (text, tooltip, visibility, enabled) and screen bounds.

Clicks on browser UI are real X11 input at a view's bounds (xdotool), so they
take the same path as a user's click.

With OGANESSON_E2E_WAYLAND=1 the browser runs on Wayland instead: labwc runs
nested in the Xvfb display (its X11 backend), so the same X11 input reaches
the browser as real Wayland pointer and keyboard events, with serials (drag
and drop starts real Wayland drags). The browser window is maximized, so its
view bounds line up with the screen.

What's here:

- BrowserTest: one Browser per test class (`browser_args`, `first_run`,
  `prefs`, `local_state`, `browser_env`, `debugging_pipe`, `wayland` to run
  on Wayland whatever OGANESSON_E2E_WAYLAND says, `wait_ubo`); each test also
  fails on a crash or FATAL line.
- Browser: `start()` (restart on the same profile), `stop()` (also ends what
  the browser started under its root; the harness stops every browser left
  when it exits, also on SIGTERM or SIGHUP),
  `follow_relaunch()` (after the browser restarted itself); with `wait_ubo`,
  both return only once the bundled uBlock Origin filters; pages with
  `page(url_part)`, `new_tab(url)`, `close_target(page)`, `close_window(id)`, `targets()`,
  `browser_call(method)`, `pipe_call(method)` (PWA); views with `views(cls, **props)`,
  `wait_view(cls, **props)`, `wait_settled(find)`, `menus()`, `ubo_background()`, `wait_ubo_menu()`; real input with `click_view(view)`,
  `click_element(page, selector, button, repeat)`, `key(*keys)`, `xdotool(...)`;
  add-ons with `extension_background(id)`, `extension_info(id)`,
  `extension_errors(id)` (with `prefs = DEVELOPER_MODE`), `open_popup(id)`;
  `root`, `profile`, `home` and `log_path` for files.
- Page: `eval(js)` (awaits promises; a user gesture unless `gesture=False`),
  `click(selector, button)`, `call(method)`.
- Server: local HTTP(S) `routes`, with `requests`, `headers` and `bodies` seen.
- wait_for(check): polls until `check()` is truthy.
- installed_env(folder): `browser_env` for a browser installed as a package.
- unpack_xpi(xpi, folder): an .xpi unpacked for --load-extension;
  extension_id(folder): the ID of the add-on loaded from there.
- amo_signed(files, signer_id) and zipped(files): a .xpi to install from a
  download, signed as AMO signs one, by signing_root(), which a browser
  started with signature_root_arg() trusts; with SHA-1 or a COSE signature
  too by its `sha1` and `cose`.

Tests to copy from: test_ubo_restart.py for the bundled uBlock Origin,
test_tab_behavior.py for a test extension loaded with --load-extension,
test_harness.py for an add-on from an .xpi, its errors and its popup,
extension_test_utils.py for a port of one of Firefox's own WebExtensions tests.

To explore outside a suite, run a script from tools/e2e with
OGANESSON_BINARY=../../work/helium-linux/build/src/out/Default/oganesson and
TMPDIR=../../work/tmp that starts `harness.Browser()`; add-on errors are the
`CONSOLE` lines of its `browser.log`.

From its import on, a script that imports this module and what it starts
run with the CPUs and memory of the build containers (build_slice.py).

Needs Python 3, Xvfb, xdotool and xwd (screen pixels), labwc or docker for
Wayland, bwrap (bubblewrap) for a browser with policies, openssl for signed .xpi files, and pdftotext (poppler) for printed pages.
Stdlib only.
"""

import atexit
import base64
import ctypes
import functools
import hashlib
import http.server
import io
import inspect
import json
import os
import re
import resource
import select
import shutil
import signal
import socket
import ssl
import struct
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import build_slice

# Before any browser or display starts.
build_slice.enter()

BINARY = Path(os.environ.get('OGANESSON_BINARY', ''))
# Failed runs keep their profile and log here for inspection.
KEEP = os.environ.get('OGANESSON_E2E_KEEP') == '1'
WAYLAND = os.environ.get('OGANESSON_E2E_WAYLAND') == '1'
# Lines the browser writes to stderr on a crash or a failed (D)CHECK, and the
# ASan build (oganesson.py build --asan) on a memory error.
FATAL_MARKERS = ('FATAL:', 'Check failed', 'DanglingPtr', 'Received signal', 'ERROR: AddressSanitizer')
# For the ASan build. To color a report, ASan calls isatty(), which newer glibc
# does with TCGETS2. The sandbox allows only TCGETS, so it kills the renderer and
# the report is lost. Nor can a sandboxed process start the symbolizer;
# tools/valgrind/asan/asan_symbolize.py in Chromium's tree adds the names to a log.
ASAN_OPTIONS = 'color=never:symbolize=0'
WINDOW = (1300, 850)
# Helium's bundled uBlock Origin.
UBO = 'blockjmkbacgjkknlgpkjjiijinjdanf'
# `prefs` with developer mode on: chrome://extensions then keeps add-ons'
# runtime errors, which extension_errors() reads.
DEVELOPER_MODE = {'extensions': {'ui': {'developer_mode': True}}}
# Browsers not stopped yet, which the harness stops when it exits.
BROWSERS = set()
LIBC = ctypes.CDLL(None)


def die_with_harness():
    """preexec_fn: the child gets SIGTERM when the harness dies, even by
    SIGKILL. A browser that relaunched itself isn't covered: its parent is the
    old browser. Nor does it dump core: a renderer that a test crashes would
    stay for the many seconds that writing its core takes, and only then be
    gone for the browser. The kernel ignores a limit of 0 when core_pattern is
    a pipe, but takes 1 as no dump (core(5)). Crashpad's dump stays in the
    profile."""
    LIBC.prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
    hard = resource.getrlimit(resource.RLIMIT_CORE)[1]
    if hard != 0:
        resource.setrlimit(resource.RLIMIT_CORE, (1, hard))


def processes(text):
    """Processes whose command line contains `text`."""
    found = []
    for entry in Path('/proc').iterdir():
        try:
            if entry.name.isdigit() and text.encode() in (entry / 'cmdline').read_bytes():
                found.append(Relaunched(int(entry.name)))
        except OSError:
            continue
    return found


def end(*procs):
    """Terminates Popen or Relaunched processes, and kills those left after
    15 s. One deadline for all: detach.sh --stop kills the run after 60 s."""
    procs = [proc for proc in procs if proc.poll() is None]
    for proc in procs:
        proc.terminate()
    deadline = time.monotonic() + 15
    for proc in procs:
        try:
            proc.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


# SIGTERM (detach.sh --stop) and SIGHUP end the run as Ctrl+C does, so the
# atexit handler below runs; unittest would count SystemExit as a test error.
for number in (signal.SIGTERM, signal.SIGHUP):
    signal.signal(number, signal.default_int_handler)
# A browser still here means an interrupted run: keep its log.
atexit.register(lambda: [browser.stop(failed=True) for browser in list(BROWSERS)])


def wait_for(check, timeout=15, interval=0.05, what='condition'):
    """Polls `check` until it returns something truthy, and returns it."""
    deadline = time.monotonic() + timeout
    while True:
        value = check()
        if value:
            return value
        if time.monotonic() > deadline:
            raise AssertionError(f'timed out after {timeout}s waiting for {what}')
        time.sleep(interval)


def unpack_xpi(xpi, folder):
    """Unpacks an add-on's .xpi, a zip archive, into `folder` for
    --load-extension, and returns the folder."""
    with zipfile.ZipFile(xpi) as archive:
        archive.extractall(folder)
    return Path(folder)


@functools.cache
def signing_root(name='test'):
    """The certificate of a test root for AMO signatures, root.pem, next to
    its key, root.key, made once per process. The browser trusts the one
    that signature_root_arg() names, as Firefox's
    xpinstall.signatures.dev-root pref picks a root for tests
    (zakius/dubna#219); another `name` makes another root."""
    folder = Path(tempfile.mkdtemp(prefix=f'oganesson-signing-root-{name}-'))
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '3650',
                    '-subj', f'/CN={name}.signing-root.oganesson.test',
                    '-keyout', 'root.key', '-out', 'root.pem'],
                   cwd=folder, check=True, capture_output=True)
    return folder / 'root.pem'


def signature_root_arg():
    """The browser's argument that has it trust signing_root()."""
    return f'--firefox-add-ons-signature-root={signing_root()}'


def cbor(value):
    """`value`, an int, bytes, str, list, dict or None, in CBOR, as COSE
    writes it; a dict's keys stay in their order."""
    def head(major, n):
        if n < 24:
            return bytes([major << 5 | n])
        size = 1 if n < 0x100 else 2 if n < 0x10000 else 4
        return bytes([major << 5 | {1: 24, 2: 25, 4: 26}[size]]) + n.to_bytes(size, 'big')

    if value is None:
        return b'\xf6'
    if isinstance(value, int):
        return head(0, value) if value >= 0 else head(1, -1 - value)
    if isinstance(value, str):
        value = value.encode()
        return head(3, len(value)) + value
    if isinstance(value, bytes):
        return head(2, len(value)) + value
    if isinstance(value, list):
        return head(4, len(value)) + b''.join(cbor(item) for item in value)
    return head(5, len(value)) + b''.join(cbor(k) + cbor(v) for k, v in value.items())


def ecdsa_p1363(der, size):
    """The DER ECDSA signature `der` as COSE has it: r and s, `size` bytes
    each."""
    # SEQUENCE { INTEGER r, INTEGER s }, with one-byte lengths up to P-384.
    r_length = der[3]
    r = der[4:4 + r_length]
    s = der[6 + r_length:]
    return r.lstrip(b'\0').rjust(size, b'\0') + s.lstrip(b'\0').rjust(size, b'\0')


# OpenSSL's setting that lets it sign with SHA-1, which Fedora's crypto
# policy forbids; other builds of OpenSSL ignore it.
SHA1_OPENSSL_CONF = """openssl_conf = openssl_init
[openssl_init]
alg_section = evp_properties
[evp_properties]
rh-allow-sha1-signatures = yes
"""


def amo_signed(files, signer_id, root=None, sha1=False, cose=None, cose_id=None):
    """The files of a .xpi, `files` ({path: text or bytes}), with AMO's
    signature added in META-INF/, as Firefox checks it (zakius/dubna#219):
    manifest.mf gives each file's SHA-256, mozilla.sf gives manifest.mf's,
    and mozilla.rsa is a PKCS #7 of mozilla.sf by a certificate for code
    signing whose common name is `signer_id`, issued by `root`, the
    signing_root() by default. With `sha1`, the PKCS #7 and its digests
    are SHA-1, as in AMO's older signatures. `cose` adds a COSE signature
    as AMO does (zakius/dubna#220): cose.manifest gives each file's
    SHA-256, and cose.sig is an ES384 signature of it by a P-384
    certificate from `root` for `cose_id`, the same ID by default;
    manifest.mf lists both files. `cose` is 'valid', or one way it fails:
    'broken' (wrong signature bytes), 'other-root' (a certificate from
    signing_root('other')) or 'wrong-digest' (cose.manifest's digest of
    the first file is another file's, signed as it is)."""
    root = root or signing_root()
    algorithm = 'sha1' if sha1 else 'sha256'

    def digest(content, algorithm):
        content = content.encode() if isinstance(content, str) else content
        return base64.b64encode(hashlib.new(algorithm, content).digest()).decode()

    def jar_manifest(files, algorithm):
        return 'Manifest-Version: 1.0\n\n' + ''.join(
            f'Name: {name}\n{algorithm.upper()}-Digest: {digest(content, algorithm)}\n\n'
            for name, content in files.items())

    with tempfile.TemporaryDirectory(prefix='oganesson-amo-signature-') as folder:
        folder = Path(folder)
        env = dict(os.environ)
        if sha1:
            (folder / 'sha1.cnf').write_text(SHA1_OPENSSL_CONF)
            env['OPENSSL_CONF'] = str(folder / 'sha1.cnf')

        def openssl(*args):
            subprocess.run(['openssl', *args], cwd=folder, env=env, check=True,
                           capture_output=True)

        # As AMO's add-on certificates have them.
        (folder / 'add-on.ext').write_text(
            'keyUsage = critical, digitalSignature\nextendedKeyUsage = codeSigning\n')

        def certificate(name, key, serial, common_name, issuer, *output):
            openssl('req', '-newkey', *key, '-nodes', '-subj', f'/CN={common_name}',
                    '-keyout', f'{name}.key', '-out', f'{name}.csr')
            openssl('x509', '-req', '-in', f'{name}.csr', '-CA', str(issuer),
                    '-CAkey', str(issuer.with_name('root.key')), '-set_serial', serial,
                    '-days', '1', '-extfile', 'add-on.ext', *output)

        signed = dict(files)
        if cose:
            listed = dict(files)
            if cose == 'wrong-digest':
                listed[next(iter(listed))] = 'another file'
            cose_manifest = jar_manifest(listed, 'sha256')
            issuer = signing_root('other') if cose == 'other-root' else root
            certificate('cose', ('ec', '-pkeyopt', 'ec_paramgen_curve:P-384'), '2',
                        cose_id or signer_id, issuer, '-outform', 'DER', '-out', 'cose.der')
            # The protected headers: the body's has the intermediates, none
            # here, the signature's the algorithm, ES384, and the certificate.
            body_header = cbor({4: []})
            signature_header = cbor({1: -35, 4: (folder / 'cose.der').read_bytes()})
            # RFC 8152's Sig_structure, with a null external_aad, as
            # Firefox's cose-rust builds it.
            (folder / 'signed').write_bytes(cbor(
                ['Signature', body_header, signature_header, None, cose_manifest.encode()]))
            openssl('dgst', '-sha384', '-sign', 'cose.key', '-out', 'cose.signature', 'signed')
            signature = ecdsa_p1363((folder / 'cose.signature').read_bytes(), 48)
            if cose == 'broken':
                signature = signature[:-1] + bytes([signature[-1] ^ 1])
            # A COSE_Sign, CBOR tag 98, without its payload.
            signed['META-INF/cose.manifest'] = cose_manifest
            signed['META-INF/cose.sig'] = b'\xd8\x62' + cbor(
                [body_header, {}, None, [[signature_header, {}, signature]]])

        manifest = jar_manifest(signed, algorithm)
        sf = (f'Signature-Version: 1.0\n'
              f'{algorithm.upper()}-Digest-Manifest: {digest(manifest, algorithm)}\n\n')
        (folder / 'mozilla.sf').write_text(sf)
        certificate('add-on', ('rsa:2048',), '1', signer_id, root, '-out', 'add-on.pem')
        openssl('cms', '-sign', '-binary', '-in', 'mozilla.sf', '-signer', 'add-on.pem',
                '-inkey', 'add-on.key', '-md', algorithm, '-nosmimecap', '-outform', 'DER',
                '-out', 'mozilla.rsa')
        rsa = (folder / 'mozilla.rsa').read_bytes()
    return {**signed, 'META-INF/manifest.mf': manifest, 'META-INF/mozilla.sf': sf,
            'META-INF/mozilla.rsa': rsa}


def zipped(files):
    """A .xpi, a zip archive, of `files` ({path: text or bytes})."""
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return data.getvalue()


# Firefox's pattern for an add-on ID (dubna's firefox_gecko_id.cc).
GECKO_ID = re.compile(r'\{[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\}'
                      r'|[a-z0-9-._]*@[a-z0-9-._]+', re.IGNORECASE)


def gecko_id(manifest):
    """The Gecko ID in `manifest` that the browser takes the extension ID
    from, or None."""
    for key in ('browser_specific_settings', 'applications'):
        found = manifest.get(key)
        found = found.get('gecko') if isinstance(found, dict) else None
        found = found.get('id') if isinstance(found, dict) else None
        if isinstance(found, str):
            return found if GECKO_ID.fullmatch(found) else None
    return None


def extension_id(folder):
    """The ID of the add-on loaded with --load-extension=`folder`, as Chromium
    makes it (crx_file::id_util): from the public key in the manifest's "key",
    or else from its Gecko ID (gecko_id()), or else from the folder's absolute
    path, the first 16 bytes of the SHA-256 in hex, with the letters a to p for
    the digits."""
    try:
        manifest = json.loads((Path(folder) / 'manifest.json').read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        manifest = {}
    manifest = manifest if isinstance(manifest, dict) else {}
    try:
        source = base64.b64decode(manifest['key'], validate=True)
    except (ValueError, KeyError, TypeError):
        found = gecko_id(manifest)
        source = (found or str(Path(folder).resolve())).encode()
    digest = hashlib.sha256(source).hexdigest()[:32]
    return digest.translate(str.maketrans('0123456789abcdef', 'abcdefghijklmnop'))


def installed_env(folder):
    """Env for a browser that finds its .desktop file, as after a package
    install, whether or not this machine has one: it can then be the default
    browser, so onboarding asks. `folder` becomes its XDG_DATA_HOME, and a
    stub `xdg-settings` in it answers that oganesson isn't the default, so
    neither the host's xdg-utils nor its settings decide the step."""
    (folder / 'applications').mkdir(parents=True, exist_ok=True)
    (folder / 'applications/oganesson.desktop').write_text(
        '[Desktop Entry]\nType=Application\nName=oganesson\nExec=oganesson %U\n')
    (folder / 'bin').mkdir(exist_ok=True)
    (folder / 'bin/xdg-settings').write_text('#!/bin/sh\necho no\n')
    (folder / 'bin/xdg-settings').chmod(0o755)
    return {'XDG_DATA_HOME': str(folder),
            'PATH': f'{folder / "bin"}:{os.environ["PATH"]}'}


class WebSocket:
    """A minimal RFC 6455 client: text frames, no extensions."""

    def __init__(self, url, timeout=30, handshake_timeout=None):
        parts = urllib.parse.urlparse(url)
        self.sock = socket.create_connection((parts.hostname, parts.port),
                                             timeout=handshake_timeout or timeout)
        try:
            self._handshake(url, parts, timeout)
        except BaseException:
            self.sock.close()
            raise

    def _handshake(self, url, parts, timeout):
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f'GET {parts.path or "/"} HTTP/1.1\r\n'
                           f'Host: {parts.hostname}:{parts.port}\r\n'
                           'Upgrade: websocket\r\nConnection: Upgrade\r\n'
                           f'Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n').encode())
        self.stream = self.sock.makefile('rb')
        status = self.stream.readline()
        if b' 101 ' not in status:
            raise ConnectionError(f'websocket upgrade to {url} failed: {status!r}')
        while self.stream.readline() not in (b'\r\n', b''):
            pass
        self.sock.settimeout(timeout)

    def send(self, text):
        data = text.encode()
        header = bytearray([0x81])
        if len(data) < 126:
            header.append(0x80 | len(data))
        elif len(data) < 1 << 16:
            header += bytes([0x80 | 126]) + struct.pack('>H', len(data))
        else:
            header += bytes([0x80 | 127]) + struct.pack('>Q', len(data))
        mask = os.urandom(4)
        self.sock.sendall(bytes(header) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _read(self, n):
        data = self.stream.read(n)
        if len(data) < n:
            raise ConnectionError('websocket closed')
        return data

    def recv(self):
        message = b''
        while True:
            first, second = self._read(2)
            length = second & 0x7f
            if length == 126:
                length = struct.unpack('>H', self._read(2))[0]
            elif length == 127:
                length = struct.unpack('>Q', self._read(8))[0]
            payload = self._read(length)
            opcode = first & 0x0f
            if opcode == 0x8:
                raise ConnectionError('websocket closed')
            if opcode in (0x9, 0xa):  # ping, pong: servers here never ping
                continue
            message += payload
            if first & 0x80:
                return message.decode()

    def close(self):
        if hasattr(self, 'stream'):
            self.stream.close()
        self.sock.close()

    __del__ = close


class Session:
    """A DevTools protocol connection. Events are kept in `events`."""

    def __init__(self, url, handshake_timeout=None):
        self.ws = WebSocket(url, handshake_timeout=handshake_timeout)
        self.next_id = 0
        self.events = []

    def call(self, method, **params):
        self.next_id += 1
        self.ws.send(json.dumps({'id': self.next_id, 'method': method, 'params': params}))
        while True:
            message = json.loads(self.ws.recv())
            if message.get('id') == self.next_id:
                if 'error' in message:
                    raise RuntimeError(f'{method}: {message["error"]}')
                return message.get('result', {})
            if 'method' in message:
                self.events.append(message)

    def close(self):
        self.ws.close()


class Page(Session):
    """A Chrome DevTools target: a tab, an extension page, a popup."""

    def __init__(self, target):
        super().__init__(target['webSocketDebuggerUrl'])
        self.id = target['id']
        self.url = target['url']

    def eval(self, expression, gesture=True):
        """Evaluates `expression` (awaiting a promise) and returns its value.
        With `gesture`, it runs as if the user had just clicked the page."""
        result = self.call('Runtime.evaluate', expression=expression, awaitPromise=True,
                           returnByValue=True, userGesture=gesture)
        if 'exceptionDetails' in result:
            details = result['exceptionDetails']
            raise AssertionError(f'{expression!r} threw: '
                                 f'{details.get("exception", {}).get("description", details)}')
        return result['result'].get('value')

    def wait_loaded(self, what, gesture=True):
        """Waits until the page of a new tab, window or popup has loaded. It
        starts at about:blank, which is complete at once, also when the target
        has the page's url already. One eval reads both, or the page can
        replace about:blank between the two."""
        def loaded():
            try:
                return self.eval("location.href != 'about:blank' && document.readyState == 'complete'",
                                 gesture)
            except RuntimeError:  # the context of a document that went away
                return False
        wait_for(loaded, what=f'{what} to load')

    def back(self, steps=1):
        """Starts going back `steps` entries, from the browser process. An
        evaluation without its reply yet fails when a navigation commits in
        another frame host, so `history.back()` in eval() sometimes fails."""
        history = self.call('Page.getNavigationHistory')
        index = history['currentIndex'] - steps
        if index < 0:
            raise AssertionError(f'no entry {steps} back in {history}')
        self.call('Page.navigateToHistoryEntry', entryId=history['entries'][index]['id'])

    def click(self, selector, button='left'):
        """A trusted mouse click at the centre of the first match of `selector`."""
        box = self.eval(f'(() => {{ const r = document.querySelector({json.dumps(selector)})'
                        '.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()')
        for kind in ('mousePressed', 'mouseReleased'):
            self.call('Input.dispatchMouseEvent', type=kind, x=box[0], y=box[1], button=button,
                      clickCount=1)


class View:
    """A browser view from UI DevTools, with its properties at query time.
    `widget` is the node id of the widget (window, menu, bubble) it is in.
    Node ids are numbered anew on each query, so compare them only within
    one `views()` result."""

    def __init__(self, cls, props, bounds, widget=None, widget_shown=True):
        self.cls = cls
        self.props = props
        self.bounds = bounds
        self.widget = widget
        self.widget_shown = widget_shown

    def __getitem__(self, name):
        return self.props.get(name)

    def __repr__(self):
        return f'<{self.cls} {self.props.get("TooltipText") or self.props.get("Text") or self.props.get("Title") or ""}>'

    @property
    def visible(self):
        return (self.widget_shown and self.props.get('Visible') == 'true'
                and self.bounds['width'] > 0)

    @property
    def center(self):
        b = self.bounds
        return b['x'] + b['width'] // 2, b['y'] + b['height'] // 2


class Xvfb:
    """A private X display. Xvfb picks a free number itself (-displayfd), so
    parallel runs don't collide, and writes it once it takes clients. Without
    -noreset it resets when its last client leaves, and refuses one that is
    connecting then, such as a browser that relaunched itself."""

    def __init__(self):
        reader, writer = os.pipe()
        self.proc = subprocess.Popen(
            ['Xvfb', '-displayfd', str(writer), '-screen', '0', '1400x900x24', '-nolisten', 'tcp',
             '-noreset'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, pass_fds=(writer,),
            preexec_fn=die_with_harness)
        os.close(writer)
        with os.fdopen(reader) as numbers:
            if not select.select([numbers], [], [], 15)[0]:
                raise AssertionError('timed out after 15s waiting for Xvfb')
            number = numbers.readline().strip()
        if not number:
            raise AssertionError(f'Xvfb exited with {self.proc.wait()}')
        self.display = f':{number}'

    def stop(self):
        self.proc.terminate()
        self.proc.wait()


LABWC_IMAGE = 'oganesson-e2e-labwc'


@functools.cache
def has_labwc():
    """Whether the tests that need Wayland can run: labwc is installed, or
    docker runs, which starts it from an image."""
    if shutil.which('labwc'):
        return True
    return bool(shutil.which('docker')) and subprocess.run(
        ['docker', 'info'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        check=False).returncode == 0


@functools.cache
def labwc_image():
    """The image of labwc/Dockerfile, built when it isn't there yet."""
    subprocess.run(['docker', 'build', '-q', '-t', LABWC_IMAGE, str(Path(__file__).resolve().parent / 'labwc')],
                   check=True, stdout=subprocess.DEVNULL)
    return LABWC_IMAGE


class Labwc:
    """labwc nested in an Xvfb display, without the user's configuration. Where
    it isn't installed, it runs in a container, which shares only the display's
    socket, the configuration and the folder with labwc's own socket."""

    def __init__(self, xvfb, root):
        self.runtime = root / 'xdg'
        self.runtime.mkdir(mode=0o700)
        config = root / 'labwc'
        config.mkdir()
        (config / 'autostart').write_text('')
        env = {k: v for k, v in os.environ.items() if k in ('PATH', 'USER', 'LANG')}
        env.update(HOME=str(root), DISPLAY=xvfb.display, XDG_RUNTIME_DIR=str(self.runtime),
                   WLR_BACKENDS='x11', WLR_RENDERER='pixman')
        command = ['labwc', '-C', str(config)]
        if not shutil.which('labwc'):
            # --sig-proxy, docker's default, hands on the SIGTERM of stop() and
            # of die_with_harness(), and --rm then removes the container.
            x11_socket = f'/tmp/.X11-unix/X{xvfb.display[1:]}'
            command = ['docker', 'run', '--rm', '--init', '--network=none',
                       '--security-opt=label=disable', f'--user={os.getuid()}:{os.getgid()}',
                       f'--volume={x11_socket}:{x11_socket}', f'--volume={config}:{config}:ro',
                       f'--volume={self.runtime}:{self.runtime}', '--env=HOME=/tmp',
                       *(f'--env={name}={env[name]}' for name in (
                           'DISPLAY', 'XDG_RUNTIME_DIR', 'WLR_BACKENDS', 'WLR_RENDERER')),
                       labwc_image(), *command]
            env = None  # docker's client reads its own configuration.
        self.proc = subprocess.Popen(command, env=env,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     preexec_fn=die_with_harness)

        def started():
            if self.proc.poll() is not None:
                raise AssertionError(f'labwc exited with {self.proc.returncode}')
            return (self.runtime / 'wayland-0').exists()
        wait_for(started, what='labwc')

    def stop(self):
        self.proc.terminate()
        self.proc.wait()


class Browser:
    """The oganesson binary on an Xvfb display, with a throwaway profile and HOME."""

    def __init__(self, args=(), first_run=False, prefs=None, env=None, pipe=False,
                 wayland=WAYLAND, local_state=None, wait_ubo=False, window_flags=True):
        if not BINARY.is_file():
            raise unittest.SkipTest(f'no browser binary at {BINARY!s}; run ./oganesson.py build --release')
        # A test may start another copy of the browser on the profile.
        self.binary = BINARY
        self.root = Path(tempfile.mkdtemp(prefix='oganesson-e2e-'))
        self.profile = self.root / 'profile'
        # The browser's temporary files, such as an add-on unpacked for its
        # install prompt, which stay when it is stopped then. In /tmp, since
        # the path of its singleton socket there has to be short.
        self.temp = Path(tempfile.mkdtemp(prefix='oganesson-tmp-', dir='/tmp'))
        # Downloads, caches and keyrings go under this HOME, not the user's.
        self.home = self.root / 'home'
        (self.home / 'Downloads').mkdir(parents=True)
        self.log_path = self.root / 'browser.log'
        if prefs:
            (self.profile / 'Default').mkdir(parents=True)
            (self.profile / 'Default/Preferences').write_text(json.dumps(prefs))
        if not first_run:
            # Setup finished, as on a browser past its first run: until then
            # every browser traffic row is held (test_setup).
            local_state = dict(local_state or {})
            local_state['browser_traffic'] = {
                'setup_finished': True, **local_state.get('browser_traffic', {})}
        if local_state:
            self.profile.mkdir(parents=True, exist_ok=True)
            (self.profile / 'Local State').write_text(json.dumps(local_state))
        self.xvfb = Xvfb()
        self.labwc = Labwc(self.xvfb, self.root) if wayland else None
        self.args = list(args) + ([] if first_run else ['--no-first-run'])
        self.extra_env = dict(env or {})
        # --remote-debugging-pipe as well, for the domains only a pipe gets
        # (PWA); see pipe_call().
        self.pipe = pipe
        self.wait_ubo = wait_ubo
        self.window_flags = window_flags
        # Policies (name: value) that the next start sets.
        self.policies = {}
        # A folder that the next start sees as /usr/lib/mozilla.
        self.system_mozilla = None
        self.proc = None
        self.log_offset = 0
        BROWSERS.add(self)
        try:
            self.start()
        except BaseException:
            self.stop(failed=True)
            raise

    def env(self):
        # Nothing from the user's session: no D-Bus, Wayland or desktop
        # environment, so the browser doesn't reach into it (for example, the
        # proxy settings button starts the desktop's own settings app).
        env = {k: v for k, v in os.environ.items()
               if k in ('PATH', 'USER', 'LOGNAME', 'LANG', 'LC_ALL', 'TZ')}
        env.update(HOME=str(self.home), TMPDIR=str(self.temp), DISPLAY=self.xvfb.display,
                   ASAN_OPTIONS=ASAN_OPTIONS)
        env.update(self.extra_env)  # may set its own HOME
        if self.labwc:
            env.update(WAYLAND_DISPLAY='wayland-0', XDG_RUNTIME_DIR=str(self.labwc.runtime))
        return env

    def system_command(self):
        """The command that runs the browser with `policies` and
        `system_mozilla`. It reads them only from /etc/oganesson and
        /usr/lib/mozilla, so it gets an /etc or a /usr/lib of its own: the
        system's entries and that folder."""
        command = []
        if self.policies:
            managed = self.root / 'policies/managed'
            managed.mkdir(parents=True, exist_ok=True)
            (managed / 'test.json').write_text(json.dumps(self.policies))
            command += [*self.entries_without('/etc', 'oganesson'),
                        '--ro-bind', str(managed.parent), '/etc/oganesson/policies']
        if self.system_mozilla:
            command += [*self.entries_without('/usr/lib', 'mozilla'),
                        '--ro-bind', str(self.system_mozilla), '/usr/lib/mozilla']
        if not command:
            return []
        return ['bwrap', '--die-with-parent', '--dev-bind', '/', '/', *command]

    def entries_without(self, folder, name):
        """bwrap's arguments for a `folder` with the system's entries but
        `name`."""
        args = ['--tmpfs', folder]
        for entry in Path(folder).iterdir():
            if entry.is_symlink():
                args += ['--symlink', os.readlink(entry), str(entry)]
            elif entry.name != name:
                args += ['--ro-bind', str(entry), str(entry)]
        return args

    def start(self):
        """Starts (or restarts, with the same profile) the browser."""
        for name in ('DevToolsActivePort', 'UIDevToolsActivePort'):
            (self.profile / name).unlink(missing_ok=True)
        log = open(self.log_path, 'a')
        command, pass_fds = [str(self.binary)], ()
        if self.pipe:
            if self.proc:
                # A restart: the old browser's pipe ends.
                os.close(self.pipe_writer)
                os.close(self.pipe_reader)
            # The browser reads commands from fd 3 and writes replies to fd 4.
            to_browser, self.pipe_writer = os.pipe()
            self.pipe_reader, from_browser = os.pipe()
            pass_fds = (to_browser, from_browser)
            # bash: dash rejects descriptors above 9 in redirections.
            command = ['bash', '-c', f'exec "$0" "$@" 3<&{to_browser} 4>&{from_browser}',
                       str(self.binary), '--remote-debugging-pipe']
            self.pipe_next_id, self.pipe_buffer = 0, b''
        self.proc = subprocess.Popen(
            [*self.system_command(), *command, f'--ozone-platform={"wayland" if self.labwc else "x11"}',
             f'--user-data-dir={self.profile}',
             '--remote-debugging-port=0', '--enable-ui-devtools=0', '--lang=en-US',
             '--password-store=basic', '--enable-logging=stderr',
             # Not on Wayland, where the first window gets maximized (below):
             # these also set the size, position and state of every new window,
             # whatever windows.create() asks for.
             *([f'--window-size={WINDOW[0]},{WINDOW[1]}', '--window-position=0,0']
               if self.window_flags and not self.labwc else []),
             *self.args],
            env=self.env(), stdout=log, stderr=subprocess.STDOUT, pass_fds=pass_fds,
            preexec_fn=die_with_harness)
        log.close()
        for fd in pass_fds:
            os.close(fd)
        self.port = int(wait_for(lambda: self._read_port('DevToolsActivePort'), timeout=60,
                                 what='DevToolsActivePort'))
        self.ui_port = int(wait_for(lambda: self._read_port('UIDevToolsActivePort'),
                                    timeout=60, what='UIDevToolsActivePort'))
        wait_for(lambda: any(t['type'] == 'page' for t in self.targets()), what='a first tab')
        if self.labwc:
            # A Wayland client doesn't know where its window is; maximized, it
            # is at the output's origin, which is the Xvfb screen's.
            page = next(t for t in self.targets() if t['type'] == 'page')
            window = self.browser_call('Browser.getWindowForTarget', targetId=page['id'])
            self.browser_call('Browser.setWindowBounds', windowId=window['windowId'],
                              bounds={'windowState': 'maximized'})
            wait_for(lambda: self.browser_call('Browser.getWindowBounds', windowId=window['windowId'])
                     ['bounds']['windowState'] == 'maximized', what='the window maximized')
            # Its views laid out at that size.
            self.wait_view('BrowserView', match=lambda v: (v.bounds['x'], v.bounds['y']) == (0, 0))
        if self.wait_ubo:
            self.ubo_background().close()

    def follow_relaunch(self):
        """After the browser relaunched itself (Settings' Restart button):
        waits for the old process to exit and talks to the new one, which
        isn't our child. It keeps the old command line and log."""
        # The new process rewrites the port files, maybe with the same ports.
        names = ('DevToolsActivePort', 'UIDevToolsActivePort')
        old = {name: (self.profile / name).exists() and (self.profile / name).stat().st_mtime_ns
               for name in names}
        self.proc.wait(timeout=60)
        self.proc = wait_for(lambda: Relaunched.find(self.profile), timeout=60,
                             what='the relaunched browser')

        def rewritten(name):
            path = self.profile / name
            return (path.exists() and path.stat().st_mtime_ns != old[name]
                    and self._read_port(name))

        self.port = int(wait_for(lambda: rewritten(names[0]), timeout=60,
                                 what=f'a new {names[0]}'))
        self.ui_port = int(wait_for(lambda: rewritten(names[1]), timeout=60,
                                    what=f'a new {names[1]}'))
        wait_for(lambda: any(t['type'] == 'page' for t in self.targets()), what='a first tab')
        if self.wait_ubo:
            self.ubo_background().close()

    def _read_port(self, name):
        path = self.profile / name
        if self.proc.poll() is not None:
            raise AssertionError(f'browser exited with {self.proc.returncode}; see {self.log_path}')
        text = path.read_text().split() if path.exists() else []
        return text[0] if text else None

    def quit(self):
        """Closes the browser the way a user would, so it saves its session."""
        if self.proc.poll() is None:
            try:
                session = Session(self._browser_ws())
                session.call('Browser.close')
            except (OSError, RuntimeError, ConnectionError):
                self.proc.terminate()
            self.proc.wait(timeout=30)

    def stop(self, failed=False):
        BROWSERS.discard(self)
        # With it, a relaunched browser nobody followed, and crashpad handlers,
        # in process groups of their own: whatever has this root on its command line.
        own = [self.proc] if self.proc else []
        end(*own, *(proc for proc in processes(str(self.root))
                    if proc.pid not in {p.pid for p in own}))
        if self.labwc:
            self.labwc.stop()
        self.xvfb.stop()
        shutil.rmtree(self.temp, ignore_errors=True)
        # A memory error while the browser quit, which no test's tearDown sees.
        report = next((line for line in self.new_fatal_lines() if 'AddressSanitizer' in line), None)
        if failed or report or KEEP:
            print(f'\n  kept {self.root} (log: {self.log_path})')
        else:
            shutil.rmtree(self.root, ignore_errors=True)
        if report and not failed:
            raise AssertionError(f'{report}; see {self.log_path}')

    # Chrome DevTools.

    def _get(self, path, method='GET'):
        request = urllib.request.Request(f'http://127.0.0.1:{self.port}{path}', method=method)
        with urllib.request.urlopen(request, timeout=10) as response:
            body = response.read()
        return json.loads(body) if body.startswith((b'{', b'[')) else body

    def _browser_ws(self):
        return self._get('/json/version')['webSocketDebuggerUrl']

    def targets(self):
        return self._get('/json/list')

    def page(self, url_part, timeout=15):
        """Attaches to the first target whose URL contains `url_part`."""
        target = wait_for(lambda: next((t for t in self.targets() if url_part in t['url']), None),
                          timeout=timeout, what=f'a target with {url_part!r}')
        return Page(target)

    def new_tab(self, url):
        # DevTools reads the query as parameters, unescaped, so a raw `&`
        # would end the URL.
        target = self._get('/json/new?' + urllib.parse.quote(url, safe=''), method='PUT')
        self._get(f'/json/activate/{target["id"]}')
        return Page(target)

    def clear_browsing_data(self, preference):
        """Clear one category for all time through Settings. Opening the
        dialog itself would initialize the handler again and cancel an
        outstanding clear callback."""
        page = self.new_tab('chrome://settings/privacy')
        page.wait_loaded('Settings', gesture=False)
        page.eval("import('chrome://resources/js/cr.js').then(async cr => {"
                  " await cr.sendWithPromise('initializeClearBrowsingData');"
                  f" return cr.sendWithPromise('clearBrowsingData', [{json.dumps(preference)}], 4);"
                  "})", gesture=False)
        self.close_target(page)

    def close_target(self, page):
        self._get(f'/json/close/{page.id}')
        wait_for(lambda: all(t['id'] != page.id for t in self.targets()), what='the tab to close')

    def close_window(self, target_id):
        """Closes the window whose only tab is `target_id`. Its tab goes
        before the window does, and a new tab in between would land in the
        closing window and keep it open."""
        windows = len(self.views('BrowserView'))
        self.browser_call('Target.closeTarget', targetId=target_id)
        wait_for(lambda: len(self.views('BrowserView')) < windows, what='the window to close')

    def browser_call(self, method, **params):
        session = Session(self._browser_ws())
        try:
            return session.call(method, **params)
        finally:
            session.close()

    def pipe_call(self, method, **params):
        """A browser-target command over the debugging pipe (Browser(pipe=True))."""
        self.pipe_next_id += 1
        os.write(self.pipe_writer, json.dumps({'id': self.pipe_next_id, 'method': method,
                                               'params': params}).encode() + b'\0')
        while True:
            while b'\0' not in self.pipe_buffer:
                if not select.select([self.pipe_reader], [], [], 60)[0]:
                    raise AssertionError(f'timed out after 60s waiting for {method}')
                chunk = os.read(self.pipe_reader, 65536)
                if not chunk:
                    raise ConnectionError('debugging pipe closed')
                self.pipe_buffer += chunk
            message, self.pipe_buffer = self.pipe_buffer.split(b'\0', 1)
            message = json.loads(message)
            if message.get('id') == self.pipe_next_id:
                if 'error' in message:
                    raise RuntimeError(f'{method}: {message["error"]}')
                return message.get('result', {})

    # UI DevTools.

    def views(self, cls, **props):
        """Views of class `cls` whose properties equal `props` (as strings)."""
        session = self._ui_session()
        try:
            root = session.call('DOM.getDocument')['root']
            nodes = []

            def walk(node, widget):
                attrs = node.get('attributes', [])
                if node.get('nodeName') == 'Widget':
                    widget = node['nodeId']
                if 'class' in attrs and attrs[attrs.index('class') + 1] == cls:
                    nodes.append((node['nodeId'], widget))
                for child in node.get('children', []):
                    walk(child, widget)

            def properties(node):
                styles = session.call('CSS.getMatchedStylesForNode', nodeId=node)
                return {p['name']: p['value']
                        for rule in styles.get('matchedCSSRules', [])
                        for p in rule['rule']['style']['cssProperties']}

            walk(root, None)
            found = []
            for node, widget in nodes:
                try:
                    values = properties(node)
                    if all(values.get(k) == v for k, v in props.items()):
                        bounds = session.call('DOM.getNodeBoundsInScreen',
                                              nodeId=node)['boundsInScreen']
                        shown = widget is None or properties(widget).get('Visible') == 'true'
                        found.append(View(cls, values, bounds, widget, shown))
                except RuntimeError as error:
                    # A view removed since DOM.getDocument (the toolbar
                    # changes as a download starts) isn't there any more.
                    if 'not found' not in str(error):
                        raise
            return found
        finally:
            session.close()

    def _ui_session(self):
        """A new UI DevTools connection. The server takes one client at a
        time, and leaves an upgrade unanswered while it hasn't seen the last
        one close yet (a poll reconnects right away), so that is tried again."""
        deadline = time.monotonic() + 30
        while True:
            try:
                return Session(f'ws://127.0.0.1:{self.ui_port}/0', handshake_timeout=3)
            except (OSError, ConnectionError):
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.2)

    def wait_settled(self, find, timeout=15, what='views'):
        """Polls `find()`, which returns a view, a list of views or nothing,
        until what it returns stops moving, and returns that. Tabs, toolbar
        buttons and dialogs animate into place, and a click must land on them.
        """
        last = {}

        def settled():
            found = find()
            bounds = found and [v.bounds for v in (found if isinstance(found, list) else [found])]
            previous, last['bounds'] = last.get('bounds'), bounds
            return found if bounds and bounds == previous else None

        return wait_for(settled, timeout=timeout, what=what)

    def wait_view(self, cls, timeout=15, match=None, **props):
        """Waits for a visible view of class `cls` with `props` (and for which
        `match(view)` holds) to stop moving, and returns it."""
        return self.wait_settled(lambda: next((v for v in self.views(cls, **props)
                                               if v.visible and (match is None or match(v))), None),
                                 timeout=timeout, what=f'a visible {cls} with {props}')

    def menus(self):
        """Open menus, in the order they opened. Each is a list of its item
        groups (split at separators), each group a list of MenuItemViews, top
        to bottom. An item's `Title` is its label as in the menu model, with
        `&&` for an ampersand and `&` before a mnemonic.

        A menu being rebuilt, as a context menu is when an asynchronous check
        changes its items, reads as part of its items: the menus come back
        once two reads 0.1 s apart agree, or after 2 s.
        """
        def shape(menus):
            return [[[(v.widget, v['Title']) for v in group] for group in menu]
                    for menu in menus]
        last = self._menus()
        for _ in range(20):
            time.sleep(0.1)
            menus = self._menus()
            if shape(menus) == shape(last):
                return menus
            last = menus
        return last

    def _menus(self):
        widgets = {}
        for view in self.views('MenuItemView'):
            if view.visible:
                widgets.setdefault(view.widget, []).append(view)
        menus = []
        # Widget node ids grow as widgets are created.
        for widget in sorted(widgets):
            items = sorted(widgets[widget], key=lambda v: v.bounds['y'])
            groups = [[items[0]]]
            for above, item in zip(items, items[1:]):
                if item.bounds['y'] > above.bounds['y'] + above.bounds['height']:
                    groups.append([])
                groups[-1].append(item)
            menus.append(groups)
        return menus

    def ubo_background(self, extension_id=UBO):
        """uBlock Origin's background page once it filters. Seeing Chromium,
        uBlock restarts itself on its first launch, before it filters:
        the target keeps its URL while its first page goes away, and an eval
        landing in between fails, so each try attaches anew."""
        url = f'chrome-extension://{extension_id}/background.html'

        def ready():
            page = None
            try:
                # The listed target can be the page that just went away.
                page = self.page(url, timeout=60)
                if page.eval('self.µBlock?.readyToFilter'):
                    return page
            except (OSError, RuntimeError, ConnectionError):
                pass
            if page:
                page.close()
        return wait_for(ready, timeout=60, what="uBlock Origin's background page")

    # Add-ons.

    def extension_background(self, extension_id, timeout=15):
        """Attaches to the add-on's background page or service worker."""
        prefix = f'chrome-extension://{extension_id}/'
        target = wait_for(lambda: next((t for t in self.targets() if t['url'].startswith(prefix)
                                        and t['type'] in ('background_page', 'service_worker')),
                                       None), timeout=timeout, what=f'the background of {prefix}')
        page = Page(target)
        # A page's target has its address while it still shows about:blank, which
        # can't load anything. A worker's is there before the worker has its own
        # address, and until then asking for it, or a rejected promise, crashes it.
        # It gets chrome.runtime later, right before its script runs.
        ready = ('!!globalThis.chrome?.runtime' if target['type'] == 'service_worker'
                 else "location.href != 'about:blank'")

        def started():
            try:
                return page.eval(ready, gesture=False)
            except RuntimeError:  # the context of about:blank went away
                return False
        wait_for(started, timeout=timeout, what=f'the background of {prefix} to start')
        return page

    def download(self, url, path, gesture=True):
        """Downloads `path` from a new tab at `url`, a page of the same
        server, as a click on a link to it does, or as the page does by
        itself without `gesture`. Returns the tab."""
        page = self.new_tab(url)
        # Without a gesture of its own: one would last for the next call.
        wait_for(lambda: page.eval('location.href + document.readyState', gesture=False)
                 == url + 'complete', what='the page')
        page.eval(f"location.href = '{path}'", gesture=gesture)
        return page

    def accept_install_prompt(self):
        """Clicks "Add extension" in the install prompt of an add-on, once it
        can be clicked."""
        button = self.wait_view(
            'MdTextButton', match=lambda v: v['Enabled'] == 'true' and v['Text'] == 'Add extension')
        self.click_view(button)

    def extension_info(self, extension_id, collect_errors=False):
        """What chrome://extensions knows of the add-on (developerPrivate's
        ExtensionInfo: `name`, `installWarnings`, `manifestErrors`,
        `runtimeErrors`, ...), from that page in a tab of its own. With
        `collect_errors`, the page first turns on the add-on's error
        collection, which an add-on from --load-extension starts without."""
        page = self.new_tab('chrome://extensions')
        try:
            wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
            if collect_errors:
                page.eval('chrome.developerPrivate.updateExtensionConfiguration('
                          f'{{extensionId: {json.dumps(extension_id)}, errorCollection: true}})')
            return page.eval(f'chrome.developerPrivate.getExtensionInfo({json.dumps(extension_id)})')
        finally:
            self.close_target(page)

    def install_warnings(self, extension_id):
        """The add-on's install warnings, which are Firefox's manifest
        warnings. In developer mode chrome://extensions has its error console
        on and gives them as `manifestErrors`, recorded when the add-on
        installs, and leaves `installWarnings` empty. An add-on from
        --load-extension shows none in either."""
        info = self.extension_info(extension_id)
        return info['installWarnings'] + [e['message'] for e in info['manifestErrors']]

    def extension_errors(self, extension_id):
        """The add-on's errors: the warnings and errors chrome://extensions
        shows, then its console messages (the `CONSOLE` lines of browser.log,
        of every level, from its start). chrome://extensions keeps runtime
        errors in developer mode (`prefs = DEVELOPER_MODE`), from the first
        call of this on."""
        info = self.extension_info(extension_id, collect_errors=True)
        errors = info['installWarnings'] + [e['message']
                                            for e in info['manifestErrors'] + info['runtimeErrors']]
        sources = (f'chrome-extension://{extension_id}/', f'moz-extension://{extension_id}/')
        with open(self.log_path, errors='replace') as log:
            # An unchecked lastError has the line that called the API on a
            # line of its own.
            lines = log.read().replace('\n    at ', ' at ').splitlines()
        errors += [line for line in lines
                   if 'CONSOLE' in line and any(source in line for source in sources)]
        return errors

    def open_popup(self, extension_id, title=None):
        """Opens the add-on's toolbar popup with a real click on its button,
        which it pins to the toolbar first, and attaches to the popup. The
        button's tooltip is `title`, the action's title in the manifest, or
        the add-on's name."""
        button = self.toolbar_button(extension_id, title)
        prefix = f'chrome-extension://{extension_id}/'
        before = {t['id'] for t in self.targets()}
        self.click_view(button)
        target = wait_for(lambda: next((t for t in self.targets() if t['id'] not in before
                                        and t['url'].startswith(prefix)), None),
                          what=f'the popup of {extension_id}')
        return Page(target)

    def toolbar_button(self, extension_id, title=None):
        """The add-on's toolbar button, which this pins to the toolbar. Its
        tooltip is `title`, the action's title in the manifest, or the add-on's
        name."""
        page = self.new_tab('chrome://extensions')
        try:
            wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
            name = page.eval(f'chrome.developerPrivate.getExtensionInfo({json.dumps(extension_id)})'
                             '.then(info => info.name)')
            page.eval('chrome.developerPrivate.updateExtensionConfiguration('
                      f'{{extensionId: {json.dumps(extension_id)}, pinnedToToolbar: true}})')
        finally:
            self.close_target(page)
        tooltip = title or name

        def button():
            # Add-ons may share a name, and its button has no ID: the toolbar
            # shows the pinned add-ons in the order of the profile's list,
            # before any that it shows for a while unpinned.
            pinned = self.profile_prefs()['extensions']['pinned_extensions']['value']
            buttons = sorted((v for v in self.views('ToolbarActionView') if v.visible),
                             key=lambda v: v.bounds['x'])
            if extension_id not in pinned or len(buttons) < len(pinned):
                return None
            found = buttons[pinned.index(extension_id)]
            # The tooltip's first line: a second says the add-on's access to
            # the site ("Has access to this site").
            lines = [value.split('\n')[0] for value in found.props.values()
                     if isinstance(value, str)]
            return found if tooltip in lines else None
        return self.wait_settled(button, what=f'the toolbar button {tooltip!r}')

    def profile_prefs(self):
        """The profile's prefs as chrome://prefs-internals shows them: each
        pref's dotted name is a path of keys, and its value is under
        'value'."""
        page = self.new_tab('chrome://prefs-internals')
        try:
            # One expression: the tab's first document, blank, may give way
            # to the prefs between two, and has no body for a moment.
            text = wait_for(lambda: page.eval("document.readyState == 'complete'"
                                              ' && document.body?.innerText'), what='the prefs')
        finally:
            self.close_target(page)
        return json.loads(text)

    def wait_ubo_menu(self):
        """Waits for uBlock Origin's "Block element" context menu item, which
        it adds once it has set up the active tab's page, after the page loads.
        """
        ubo = self.page(f'chrome-extension://{UBO}/background.html')
        # An update of the item succeeds once the browser has it: the browser
        # handles the extension's menu calls in order.
        exists = ("new Promise(r => chrome.contextMenus.update('uBlock0-blockElement', {},"
                  " () => r(!chrome.runtime.lastError)))")
        try:
            wait_for(lambda: ubo.eval(exists), what='uBlock Origin\'s "Block element"')
        finally:
            ubo.close()

    # X11 input.

    def xdotool(self, *args):
        subprocess.run(['xdotool', *args], env=self.env(), check=True)

    def pixel(self, x, y):
        """The screen's color at (x, y), as (r, g, b) (ImageMagick's import)."""
        out = subprocess.run(['import', '-window', 'root', '-crop', f'1x1+{x}+{y}',
                              '-depth', '8', 'rgb:-'],
                             env=self.env(), capture_output=True, check=True).stdout
        return tuple(out[:3])

    def click_view(self, view, button=1):
        x, y = view.center
        self.xdotool('mousemove', str(x), str(y), 'click', str(button))

    def click_element(self, page, selector, button=1, repeat=1):
        """A real click (`repeat` 2: a double click) on an element of the
        active tab."""
        contents = self.wait_view('ContentsWebView')
        x, y = page.eval(f'(() => {{ const r = document.querySelector({json.dumps(selector)})'
                         '.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()')
        self.xdotool('mousemove', str(contents.bounds['x'] + int(x)),
                     str(contents.bounds['y'] + int(y)), 'click', '--repeat', str(repeat),
                     str(button))

    def key(self, *keys):
        """Keystrokes to the browser window. There is no window manager, so
        the window gets the input focus first."""
        if self.labwc:
            # labwc's output, the screen's only (and unnamed) window.
            found = subprocess.run(['xwininfo', '-root', '-children'], env=self.env(),
                                   capture_output=True, text=True, check=True)
            window = re.findall(r'^\s+(0x[0-9a-f]+) ', found.stdout, re.M)[0]
        else:
            # xdotool exits on a window that closes while it searches (a
            # menu, a tooltip), finding nothing: it tries again.
            window = wait_for(lambda: next(iter(subprocess.run(
                ['xdotool', 'search', '--onlyvisible', '--name', ' - oganesson$'],
                env=self.env(), capture_output=True, text=True, check=False).stdout.split()), None),
                what='the browser window')
        self.xdotool('windowfocus', '--sync', window)
        self.xdotool('key', *keys)

    def answer_save_dialog(self, key='Return', replace=False):
        """Presses `key` in the save dialog (GTK's), which saves the file
        under the name it proposes, or Escape cancels. With `replace`, the
        file exists: also says yes to GTK's question whether to replace it,
        a window without a name."""
        def windows(*which):
            return set(subprocess.run(
                ['xdotool', 'search', '--onlyvisible', '--maxdepth', '1', *which],
                env=self.env(), capture_output=True, text=True, check=False).stdout.split())

        dialog, = wait_for(lambda: windows('--name', '^Save File$'), what='the save dialog')
        # Chromium ignores an answer to a dialog that has only just opened
        # (kMinDisplayDuration).
        time.sleep(1)
        before = wait_for(lambda: windows('--class', '.'), what='the windows')
        self.xdotool('windowfocus', '--sync', dialog, 'key', key)
        if replace:
            question, = wait_for(lambda: windows('--class', '.') - before,
                                 what='the question whether to replace the file')
            self.xdotool('windowfocus', '--sync', question, 'key', 'Return')

    # Health.

    def alive(self):
        return self.proc.poll() is None

    def new_fatal_lines(self):
        """FATAL/(D)CHECK lines logged since the previous call."""
        with open(self.log_path, errors='replace') as log:
            log.seek(self.log_offset)
            text = log.read()
            self.log_offset = log.tell()
        return [line for line in text.splitlines() if any(m in line for m in FATAL_MARKERS)]


class Relaunched:
    """A process that isn't our child (a relaunched browser), with the Popen
    calls the harness uses."""

    def __init__(self, pid):
        self.pid, self.returncode = pid, None

    @staticmethod
    def find(profile):
        """The browser process (no --type) running on `profile`, if any."""
        for entry in Path('/proc').iterdir():
            try:
                args = (entry / 'cmdline').read_bytes().rstrip(b'\0').split(b'\0')
                # The release build's relaunched browser has a single argument
                # there, its command line joined with spaces.
                if len(args) == 1:
                    args = args[0].split(b' ')
            except (OSError, ValueError):
                continue
            if (f'--user-data-dir={profile}'.encode() in args
                    and not any(a.startswith(b'--type=') for a in args)):
                return Relaunched(int(entry.name))
        return None

    def poll(self):
        if self.returncode is None:
            try:
                state = Path(f'/proc/{self.pid}/stat').read_text().rsplit(')', 1)[1].split()[0]
            except OSError:
                state = 'X'
            if state in ('Z', 'X'):
                self.returncode = 0
        return self.returncode

    def wait(self, timeout=None):
        try:
            wait_for(lambda: self.poll() is not None, timeout=3600 if timeout is None else timeout,
                     what=f'process {self.pid} to exit')
        except AssertionError:
            raise subprocess.TimeoutExpired(str(self.pid), timeout)
        return self.returncode

    def terminate(self):
        self._signal(15)

    def kill(self):
        self._signal(9)

    def _signal(self, number):
        try:
            os.kill(self.pid, number)
        except ProcessLookupError:
            pass


class Server:
    """A local HTTP server. `routes` maps a path to (status, headers, body), or
    to a function of the request's headers (and of its body, if it takes two
    arguments) that returns them; a header whose
    value is a list is sent once for each value (Set-Cookie). A body that is
    an iterable of bytes, not bytes, is sent in its parts, each as soon as it
    comes (a page that loads slowly). With `tls`, a
    (certificate, key) pair of files, it speaks HTTPS; with `ipv6`, it listens
    on ::1 instead of 127.0.0.1. `requests` lists the paths the browser asked for, in order; `headers` maps a
    path to the headers of its last request, and `bodies` to the body of its
    last POST; `posts` lists every POST's body, in order."""

    def __init__(self, routes, tls=None, ipv6=False):
        self.routes = routes
        self.scheme = 'https' if tls else 'http'
        self.requests = []
        self.headers = {}
        self.bodies = {}
        self.posts = []
        routes_ref, requests_ref, headers_ref = self.routes, self.requests, self.headers
        bodies_ref, posts_ref = self.bodies, self.posts

        class Handler(http.server.BaseHTTPRequestHandler):

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
                self.body = body
                bodies_ref[urllib.parse.urlparse(self.path).path] = body
                posts_ref.append(body)
                self.do_GET()

            def do_GET(self):
                # T3 Code probes every new local port every 15 s with "GET /"
                # as "node": only the browser's requests count, also those whose
                # user agent an add-on changed.
                if self.headers.get('User-Agent') == 'node':
                    self.send_error(404)
                    return
                requests_ref.append(urllib.parse.urlparse(self.path).path)
                headers_ref[requests_ref[-1]] = dict(self.headers)
                route = routes_ref.get(urllib.parse.urlparse(self.path).path)
                if callable(route):
                    route = route(self.headers) if len(
                        inspect.signature(route).parameters) == 1 else route(
                        self.headers, getattr(self, 'body', b''))
                status, headers, body = route if route else (404, {}, b'not found')
                self.send_response(status)
                for key, value in headers.items():
                    for each in value if isinstance(value, list) else [value]:
                        self.send_header(key, each)
                if isinstance(body, bytes):
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                # A body in parts: each goes as it comes, and the closed
                # connection ends the body.
                self.end_headers()
                for part in body:
                    self.wfile.write(part)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer
        if ipv6:
            server = type('Server', (server,), {'address_family': socket.AF_INET6})
        self.httpd = server(('::1' if ipv6 else '127.0.0.1', 0), Handler)
        self.port = self.httpd.server_address[1]
        if tls:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(*tls)
            self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def url(self, path, host='127.0.0.1'):
        return f'{self.scheme}://{host}:{self.port}{path}'

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class BrowserTest(unittest.TestCase):
    """One browser per test class. Every test also checks that it didn't crash."""

    browser_args = ()
    first_run = False
    prefs = None
    local_state = None
    browser_env = None
    debugging_pipe = False
    wayland = WAYLAND
    # Whether the browser starts with --window-size and --window-position, which
    # also decide where every window that an add-on opens goes.
    window_flags = True
    # Whether a start waits until the bundled uBlock Origin filters, about a
    # second: on a new profile it restarts itself, then loads its lists. It
    # runs either way, as shipped. Without the wait, a page loaded in the
    # first moments may go unfiltered, and later ones wait for its lists.
    wait_ubo = False

    @classmethod
    def setUpClass(cls):
        cls.browser = Browser(cls.browser_args, first_run=cls.first_run, prefs=cls.prefs,
                              env=cls.browser_env, pipe=cls.debugging_pipe,
                              wayland=cls.wayland, local_state=cls.local_state,
                              wait_ubo=cls.wait_ubo, window_flags=cls.window_flags)
        cls.failed = False

    @classmethod
    def tearDownClass(cls):
        cls.browser.stop(failed=cls.failed)

    def run(self, result=None):
        result = result or self.defaultTestResult()
        before = len(result.failures) + len(result.errors)
        super().run(result)
        if len(result.failures) + len(result.errors) > before:
            type(self).failed = True
            # A failed subtest or tearDown has no picture yet.
            if not self.failure_picture().exists():
                self.keep_failure_picture()
        return result

    def _callTestMethod(self, method):
        try:
            super()._callTestMethod(method)
        except unittest.SkipTest:
            raise
        except Exception:
            # Before tearDown, which closes what the test had open: a prompt
            # that a test waited for is gone after it.
            self.keep_failure_picture()
            raise

    def failure_picture(self):
        return self.browser.root / f'{self._testMethodName}.png'

    def keep_failure_picture(self):
        """The screen, kept with the log (ImageMagick's import, if installed)."""
        if shutil.which('import'):
            subprocess.run(['import', '-window', 'root', str(self.failure_picture())],
                           env=self.browser.env(), check=False)

    def tearDown(self):
        fatal = self.browser.new_fatal_lines()
        self.assertEqual(fatal, [], 'the browser logged a crash or a failed check')
        self.assertTrue(self.browser.alive(), 'the browser exited')
