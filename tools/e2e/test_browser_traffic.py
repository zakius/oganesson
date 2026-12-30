"""Browser traffic (oganesson/core/browser-traffic.patch, dubna's
components/browser_traffic): component update checks go direct to Google by
default, through the user's server when the rows are proxied, and nowhere
while a proxied row has no server: never back to Google, never to Helium.

--host-resolver-rules sends Google's update host to a local HTTPS server; the
user's server is plain HTTP on 127.0.0.1, which counts as localhost.
--component-updater=fast-update makes the first check come within seconds.

Widevine is Helium's on demand (helium/core/drm-consent.patch): a page that
asks for it (the EME API) gets a prompt, and only Allow downloads it, through
the DRM row's route; Linux loads it after a relaunch, which the prompt offers.
Another key system, or chrome://media-internals, doesn't prompt.

Firefox add-ons have a row of their own, which only goes direct, to
addons.mozilla.org (AMO); a local HTTPS server stands in for it.
"""

import json
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from harness import BrowserTest, Server, amo_signed, signature_root_arg, wait_for, zipped

GOOGLE_HOST = 'update.googleapis.com'
AMO_HOST = 'addons.mozilla.org'
GOOGLE_PATH = '/service/update2/json'
CRLSET = 'hfnkpimlhhgieaddgfemjhofmfblmnib'
PKI_METADATA = 'efniojlnjndmcbiieegkicadnoecjjef'
WIDEVINE = 'oimompecagnajdejgnnjijobebaeigek'
ROWS = ('certificates', 'drm', 'extensions', 'firefox_extensions', 'content_blocker',
        'dictionaries')

# A page that asks for Widevine as players do; window.drm settles to 'granted'
# or the error's name.
DRM_PAGE = b"""<!doctype html><title>DRM</title><script>
window.drm = navigator.requestMediaKeySystemAccess('com.widevine.alpha', [{
  initDataTypes: ['cenc'],
  videoCapabilities: [{contentType: 'video/mp4; codecs="avc1.42E01E"'}],
}]).then(() => 'granted', error => error.name);
</script>"""
# The same, for Clear Key, which every build has.
CLEARKEY_PAGE = DRM_PAGE.replace(b'com.widevine.alpha', b'org.w3.clearkey')

# Every component is current.
NO_UPDATE = (")]}'\n" + json.dumps({'response': {'protocol': '4.0', 'apps': [
    {'appid': app, 'status': 'ok', 'updatecheck': {'status': 'noupdate'}}
    for app in (CRLSET, PKI_METADATA, WIDEVINE)]}})).encode()


def certificate(folder, host):
    cert, key = folder / 'cert.pem', folder / 'key.pem'
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                    '-subj', f'/CN={host}', '-addext', f'subjectAltName=DNS:{host}',
                    '-keyout', str(key), '-out', str(cert)], check=True, capture_output=True)
    return str(cert), str(key)


class TrafficTest(BrowserTest):
    """A Google stand-in and a user's server, both recording."""

    # A subclass's own stand-ins, by host, and browser arguments.
    stand_ins = {}
    extra_args = ()

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-traffic-'))
        reply = (200, {'Content-Type': 'application/json'}, NO_UPDATE)
        cls.google = Server({GOOGLE_PATH: reply}, tls=certificate(cls.folder, GOOGLE_HOST))
        cls.own = Server({'/com': reply, '/connectivitycheck': (204, {}, b'')})
        rules = ','.join(f'MAP {host} 127.0.0.1:{server.port}' for host, server in
                         {GOOGLE_HOST: cls.google, **cls.stand_ins}.items())
        cls.browser_args = (f'--host-resolver-rules={rules}', '--ignore-certificate-errors',
                            '--component-updater=fast-update', *cls.extra_args)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.google.stop()
        cls.own.stop()

    def restart_with(self, traffic, widevine_consent=False):
        """Restarts the browser with Local State's browser_traffic prefs set,
        setup finished. With widevine_consent, Widevine's install prompt was
        allowed: the component updater has Widevine."""
        self.browser.quit()
        path = self.browser.profile / 'Local State'
        state = json.loads(path.read_text())
        state['browser_traffic'] = {'setup_finished': True, **traffic}
        if widevine_consent:
            state.setdefault('helium', {})['widevine_consent'] = True
        path.write_text(json.dumps(state))
        self.google.requests.clear()
        self.google.posts.clear()
        self.own.requests.clear()
        self.browser.start()

    @staticmethod
    def row(name):
        """A script expression for a row of the page, in its shadow roots."""
        return ("(function find(root) { for (const el of root.querySelectorAll('*')) {"
                " if (el.localName === 'settings-browser-traffic')"
                f" return el.shadowRoot.querySelector('#row_{name}');"
                " const found = el.shadowRoot && find(el.shadowRoot);"
                " if (found) return found; } return null; })(document)")

    def traffic_state(self):
        page = self.browser.new_tab('chrome://settings/updates')
        wait_for(lambda: page.eval("!!customElements.get('settings-browser-traffic-page')"),
                 what='the Browser traffic page')
        return page, page.eval(
            "import('chrome://resources/js/cr.js').then(cr => "
            "cr.sendWithPromise('getBrowserTraffic'))")


class DirectTest(TrafficTest):

    def test_components_check_google_directly(self):
        wait_for(lambda: any(CRLSET.encode() in body for body in self.google.posts),
                 timeout=120,
                 what="the certificate components' check at Google's update server")
        body = next(body for body in self.google.posts if CRLSET.encode() in body)
        # The Chrome Root Store and the CT log list come with the CRLSet, in
        # one check per row: Widevine's row is checked on its own.
        self.assertIn(PKI_METADATA.encode(), body)
        self.assertNotIn(WIDEVINE.encode(), body)
        self.assertEqual(self.own.requests, [])

        _, state = self.traffic_state()
        self.assertEqual(state['preset'], 'direct')
        wait_for(lambda: self.traffic_state()[1]['certificatesUpdated'] > time.time() * 1000 - 120000,
                 what='the certificate data recorded as current')

    def test_update_now_while_automatic(self):
        wait_for(lambda: any(CRLSET.encode() in body for body in self.google.posts),
                 timeout=120, what="the certificate components' first check")
        self.google.posts.clear()
        page, state = self.traffic_state()
        self.assertTrue(state['rows'][0]['automatic'])
        row = self.row('certificates')
        page.eval(f"{row}.querySelector('.update-now').click()")
        wait_for(lambda: any(CRLSET.encode() in body for body in self.google.posts),
                 timeout=30, what="Update now's check at Google's update server")
        wait_for(lambda: page.eval(f"{row}.querySelector('.good')?.textContent.trim()")
                 == 'Up to date', timeout=30, what="Update now's result on its row")

    def test_presets_set_the_rows(self):
        page, state = self.traffic_state()
        names = [row['name'] for row in state['rows']]
        self.assertEqual(names[:7], [*ROWS, 'bangs'])
        # Linux: browser updates are the package manager's.
        self.assertNotIn('browser_updates', names)
        self.assertEqual(state['browserUpdates'], 'packageManager')
        page.eval("chrome.send('applyBrowserTrafficPreset', ['shutIn'])")
        wait_for(lambda: self.traffic_state()[1]['preset'] == 'shutIn', what='Shut in')
        state = self.traffic_state()[1]
        self.assertFalse(any(row['automatic'] for row in state['rows']))
        self.assertFalse(state['healthPeriodic'])
        page.eval("chrome.send('setBrowserTrafficRow', ['certificates', true, false])")
        wait_for(lambda: self.traffic_state()[1]['preset'] == 'custom', what='Custom')
        page.eval("chrome.send('applyBrowserTrafficPreset', ['direct'])")
        wait_for(lambda: self.traffic_state()[1]['preset'] == 'direct', what='Direct')

    def test_server_must_be_https_or_local(self):
        page, _ = self.traffic_state()
        saved = page.eval("import('chrome://resources/js/cr.js').then(cr => "
                          "cr.sendWithPromise('setBrowserTrafficServer', 'http://example.org'))")
        self.assertFalse(saved)
        self.assertEqual(self.traffic_state()[1]['server'], '')
        answered = page.eval(
            "import('chrome://resources/js/cr.js').then(cr => "
            f"cr.sendWithPromise('testBrowserTrafficServer', 'http://127.0.0.1:{self.own.port}'))")
        self.assertTrue(answered)
        self.assertIn('/connectivitycheck', self.own.requests)


class ProxyTest(TrafficTest):

    def test_proxied_components_check_the_server_only(self):
        self.restart_with({
            'server': f'http://127.0.0.1:{self.own.port}/', 'drm_needed': True,
            **{row: {'route': 1} for row in ROWS}}, widevine_consent=True)
        wait_for(lambda: self.own.requests.count('/com') >= 2, timeout=120,
                 what="both component rows' checks at the user's server")
        self.assertEqual(self.google.requests, [])

    def test_proxied_rows_without_a_server_stay_idle(self):
        self.restart_with({row: {'route': 1} for row in ROWS})
        # fast-update checks within seconds; give it well past that.
        time.sleep(30)
        self.assertEqual(self.google.requests, [])
        self.assertEqual(self.own.requests, [])
        _, state = self.traffic_state()
        self.assertTrue(all(row['idle'] for row in state['rows'] if row['hasProxy']))
        self.assertTrue(state['needsServer'])


class FirefoxAddOnsRowTest(TrafficTest):
    """The Firefox add-ons row, next to the row of Chrome Web Store
    extensions. AMO has a newer version of an installed add-on."""

    GECKO_ID = 'traffic-row@oganesson.test'
    NAME = 'Browser traffic test add-on'
    API_PATH = f'/api/v5/addons/addon/{urllib.parse.quote(GECKO_ID, safe="")}/'

    @classmethod
    def setUpClass(cls):
        folder = Path(tempfile.mkdtemp(prefix='oganesson-traffic-amo-'))
        cls.addClassCleanup(shutil.rmtree, folder)
        cls.amo = Server({'/': (200, {'Content-Type': 'text/html'}, b'<p>add-ons</p>')},
                         tls=certificate(folder, AMO_HOST))
        cls.addClassCleanup(cls.amo.stop)
        cls.stand_ins = {AMO_HOST: cls.amo}
        cls.extra_args = (signature_root_arg(),)
        super().setUpClass()

    def serve(self, version):
        """AMO has the add-on's `version`, at the path this returns."""
        path = f'/{version}.xpi'
        self.amo.routes[path] = (200, {'Content-Type': 'application/x-xpinstall'}, zipped(
            amo_signed({
                'manifest.json': json.dumps({
                    'manifest_version': 2, 'name': self.NAME, 'version': version,
                    'browser_specific_settings': {'gecko': {'id': self.GECKO_ID}},
                    'background': {'scripts': ['background.js']}}),
                'background.js': '',
            }, self.GECKO_ID)))
        self.amo.routes[self.API_PATH] = (200, {'Content-Type': 'application/json'}, json.dumps(
            {'current_version': {'version': version, 'file': {
                'url': f'https://{AMO_HOST}{path}'}}}).encode())
        return path

    def version(self):
        """The installed add-on's version, or None."""
        page = self.browser.new_tab('chrome://extensions')
        try:
            wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
            return page.eval('chrome.developerPrivate.getExtensionsInfo().then(all =>'
                             f' all.find(each => each.name === {json.dumps(self.NAME)})?.version)')
        finally:
            self.browser.close_target(page)

    def wait_version(self, version):
        wait_for(lambda: self.version() == version, timeout=60, interval=0.5,
                 what=f'version {version}')

    def open_page(self):
        """The Browser traffic page, once it has the row."""
        page, _ = self.traffic_state()
        wait_for(lambda: page.eval(f"!!{self.row('firefox_extensions')}"), what='the row')
        return page

    def wait_download(self, page, value):
        download = f"{self.row('firefox_extensions')}.querySelector('.download').value"
        wait_for(lambda: page.eval(download) == value, what=f'{value} on the row')

    def test_row(self):
        self.browser.download(f'https://{AMO_HOST}/', self.serve('1.0'))
        self.browser.accept_install_prompt()
        self.wait_version('1.0')

        row = self.row('firefox_extensions')
        page = self.open_page()
        chrome_row = self.row('extensions')
        self.assertEqual(page.eval(f'{chrome_row}.nextElementSibling.id'),
                         'row_firefox_extensions')
        self.assertIn('Chrome Web Store extensions', page.eval(f'{chrome_row}.innerText'))
        text = page.eval(f'{row}.innerText')
        for part in ('Firefox add-ons', 'from addons.mozilla.org', 'Direct only'):
            self.assertIn(part, text)
        self.assertTrue(page.eval(f"{row}.querySelector('.route').hidden"))

        # The presets set it.
        self.wait_download(page, 'automatic')
        page.eval("chrome.send('applyBrowserTrafficPreset', ['shutIn'])")
        self.wait_download(page, 'onRequest')
        page.eval("chrome.send('applyBrowserTrafficPreset', ['throughServer'])")
        self.wait_download(page, 'automatic')
        page.eval("chrome.send('applyBrowserTrafficPreset', ['shutIn'])")
        self.wait_download(page, 'onRequest')

        # On request: no check at the browser's start.
        self.browser.quit()
        self.serve('2.0')
        self.amo.requests.clear()
        self.browser.start()
        self.assertEqual(self.version(), '1.0')
        # The check would have come by now.
        time.sleep(5)
        self.assertNotIn(self.API_PATH, self.amo.requests)

        page = self.open_page()
        self.wait_download(page, 'onRequest')
        page.eval(f"{row}.querySelector('.update-now').click()")
        wait_for(lambda: page.eval(f"{row}.querySelector('.good')?.textContent.trim()")
                 == 'Up to date', timeout=30, what="Update now's result on the row")
        self.assertIn(self.API_PATH, self.amo.requests)
        self.assertEqual(self.version(), '2.0')

        # Automatic on this row alone: the next version comes by itself.
        self.serve('3.0')
        page.eval(f"""(select => {{
            select.value = 'automatic';
            select.dispatchEvent(new Event('change'));
        }})({row}.querySelector('.download'))""")
        self.wait_version('3.0')
        rows = {each['name']: each['automatic'] for each in self.traffic_state()[1]['rows']}
        self.assertTrue(rows['firefox_extensions'])
        self.assertFalse(rows['extensions'])


class ListsUpdateTest(TrafficTest):
    """uBlock Origin updates its lists through the user's server
    (dubna/patches/ublock-empty-updates.patch)."""

    def test_only_a_list_with_content_counts_as_updated(self):
        """One list's address answers, the other's refuses the connection:
        uBlock reloads its lists only when one was updated."""
        with socket.socket() as unused:
            unused.bind(('127.0.0.1', 0))
            dead = f'http://127.0.0.1:{unused.getsockname()[1]}/list.txt'
            # uBlock bundles both, so it starts with its own copies, due for an update.
            def entry(url, name):
                return {'content': 'filters', 'group': 'ads', 'title': name, 'updateAfter': 5,
                        'contentURL': [url, f'assets/thirdparties/easylist/{name}.txt']}
            catalog = {'assets.json': {'content': 'internal', 'updateAfter': 13,
                                       'contentURL': [self.own.url('/ubo/assets.json')]},
                       'easylist': entry(self.own.url('/list.txt'), 'easylist'),
                       'easyprivacy': entry(dead, 'easyprivacy')}
            self.own.routes['/ubo/assets.json'] = (200, {'Content-Type': 'text/plain'},
                                                   json.dumps(catalog).encode())
            # uBlock also starts an update by itself soon after its start. The list
            # waits for the listener below, so no update ends unheard.
            listening = threading.Event()

            def easylist(_):
                listening.wait(20)
                return 200, {'Content-Type': 'text/plain'}, b'! Title: EasyList\n||ads.example^\n'
            self.own.routes['/list.txt'] = easylist
            self.restart_with({'server': self.own.url('/'),
                               **{row: {'route': 1} for row in ROWS}})
            ubo = self.browser.ubo_background()
            ubo.eval("""void (self.updated = new Promise(done => {
                self.updates = new BroadcastChannel('uBO');
                self.updates.onmessage = ({data}) => {
                    // An update that found nothing to fetch reports no list.
                    if (data.what === 'assetsUpdated' && data.assetKeys.includes('easylist')) {
                        done(data.assetKeys);
                    }
                };
            }))""")
            listening.set()
            ubo.eval('void µBlock.scheduleAssetUpdater({now: true, fetchDelay: 100, auto: true})')
            updated = ubo.eval('self.updated')
            ubo.close()
        self.assertNotIn('easyprivacy', updated)


class DrmTest(TrafficTest):
    """A page on a local server that asks for Widevine."""

    @classmethod
    def setUpClass(cls):
        cls.site = Server({'/drm.html': (200, {'Content-Type': 'text/html'}, DRM_PAGE),
                           '/clearkey.html': (200, {'Content-Type': 'text/html'}, CLEARKEY_PAGE)})
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.site.stop()

    def widevine_checked(self):
        return any(WIDEVINE.encode() in body for body in self.google.posts)

    def ask_for_drm(self):
        return self.browser.new_tab(f'http://127.0.0.1:{self.site.port}/drm.html')

    def buttons(self, text):
        return [v for v in self.browser.views('MdTextButton', Text=text) if v.visible]

    def wait_button(self, text, timeout=30):
        return self.browser.wait_settled(lambda: (self.buttons(text) or [None])[0],
                                         timeout=timeout, what=f'the {text} button')

    def click_button(self, text, timeout=30):
        """Clicks the prompt's button until it takes, as a user would: the
        prompt ignores a click that comes soon after it shows or changes, or
        that activates its window (views' input protection)."""
        button = self.wait_button(text, timeout)
        for _ in range(5):
            time.sleep(1)
            self.browser.click_view(button)
            time.sleep(1)
            if not self.buttons(text):
                return
        self.fail(f'{text} took no click')

    def allow(self):
        """Allow in Widevine's install prompt (helium_widevine_permission.cc)."""
        self.click_button('Allow')

    def wait_for_certificates(self):
        """Waits for the certificate components' first check: the component
        updater is running."""
        wait_for(lambda: any(CRLSET.encode() in body for body in self.google.posts),
                 timeout=120, what="the certificate components' check")


class DrmConsentTest(DrmTest):

    def test_widevine_waits_for_allow(self):
        self.wait_for_certificates()
        time.sleep(10)
        self.assertFalse(self.widevine_checked())
        page = self.ask_for_drm()
        self.wait_button('Allow')
        # The page learns at once that there's no Widevine.
        self.assertEqual(wait_for(lambda: page.eval('window.drm'), what='the answer'),
                         'NotSupportedError')
        time.sleep(10)
        self.assertFalse(self.widevine_checked())
        self.allow()
        wait_for(self.widevine_checked, timeout=60, what="Widevine's check after Allow")
        self.assertEqual(self.own.requests, [])
        # Google's stand-in has no update: the prompt offers to try again.
        self.wait_button('Retry', timeout=60)


class DrmOnRequestTest(DrmTest):

    def test_allowed_widevine_waits_for_update_now(self):
        self.restart_with({'drm_needed': True, 'drm': {'download': 1}},
                          widevine_consent=True)
        self.wait_for_certificates()
        time.sleep(10)
        self.assertFalse(self.widevine_checked())


class DrmFromBeforeConsentTest(DrmTest):

    def test_earlier_need_counts_as_consent(self):
        """A profile from before Chromium 159, whose Widevine came with
        Automatic once a page asked, keeps it: Helium's install would delete
        one it has no consent for."""
        self.restart_with({'drm_needed': True})
        self.browser.quit()
        state = json.loads((self.browser.profile / 'Local State').read_text())
        self.browser.start()
        self.assertTrue(state.get('helium', {}).get('widevine_consent'))


class DrmOtherKeySystemsTest(DrmTest):

    def test_clear_key_and_media_internals_dont_count(self):
        self.wait_for_certificates()
        page = self.browser.new_tab(f'http://127.0.0.1:{self.site.port}/clearkey.html')
        wait_for(lambda: page.eval('window.drm'), what='the answer')
        # It lists the key systems, which it asks the CDM registry for.
        self.browser.new_tab('chrome://media-internals/#cdms')
        time.sleep(20)
        self.assertFalse(self.widevine_checked())
        self.assertFalse(self.buttons('Allow'))


class DrmProxiedTest(DrmTest):

    def test_allow_checks_the_server(self):
        self.restart_with({'server': f'http://127.0.0.1:{self.own.port}/',
                           'drm': {'route': 1}})
        self.ask_for_drm()
        self.allow()
        wait_for(lambda: any(WIDEVINE.encode() in body for body in self.own.posts),
                 timeout=60, what="Widevine's check at the user's server")
        self.assertFalse(self.widevine_checked())


class DrmIdleTest(DrmTest):

    def test_allow_without_a_server_points_to_browser_traffic(self):
        self.restart_with({'drm': {'route': 1}})
        self.ask_for_drm()
        self.allow()
        self.click_button('Open Browser traffic')
        self.browser.page('chrome://settings/updates', timeout=30)
        time.sleep(5)
        self.assertFalse(self.widevine_checked())
        self.assertEqual(self.own.requests, [])


class DrmDownloadTest(DrmTest):
    """Widevine's check goes on to Google's update server, so the browser
    downloads the real Widevine from Google. Skips without the network."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.forwarded = []
        cls.google.routes[GOOGLE_PATH] = cls.answer

    @classmethod
    def answer(cls, headers, body):
        if WIDEVINE.encode() not in body:
            return 200, {'Content-Type': 'application/json'}, NO_UPDATE
        request = urllib.request.Request(
            f'https://{GOOGLE_HOST}{GOOGLE_PATH}', data=body,
            headers={k: v for k, v in headers.items()
                     if k.lower() == 'content-type' or k.lower().startswith('x-goog-')})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                cls.forwarded.append(True)
                return 200, {'Content-Type': 'application/json'}, response.read()
        except (urllib.error.URLError, OSError):
            cls.forwarded.append(False)
            return 503, {}, b''

    def test_page_gets_widevine_after_a_relaunch(self):
        self.ask_for_drm()
        self.allow()
        wait_for(lambda: self.forwarded, timeout=60, what="Widevine's check")
        if not self.forwarded[0]:
            self.skipTest("Google's update server is unreachable")
        wait_for(lambda: list((self.browser.profile / 'WidevineCdm').glob('*/manifest.json')),
                 timeout=300, what='Widevine downloaded and installed')
        # Until it takes, as click_button, whose look at the button afterwards
        # would find no browser.
        relaunch = self.wait_button('Relaunch', timeout=60)
        for _ in range(5):
            time.sleep(1)
            self.browser.click_view(relaunch)
            try:
                self.browser.proc.wait(timeout=5)
                break
            except subprocess.TimeoutExpired:
                pass
        self.browser.follow_relaunch()
        page = self.browser.page('/drm.html', timeout=60)
        self.assertEqual(wait_for(lambda: page.eval('window.drm'), what='the answer'),
                         'granted')

if __name__ == '__main__':
    unittest.main()
