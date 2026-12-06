"""Browser traffic (oganesson/core/browser-traffic.patch, dubna's
components/browser_traffic): component update checks go direct to Google by
default, through the user's server when the rows are proxied, and nowhere
while a proxied row has no server: never back to Google, never to Helium.

--host-resolver-rules sends Google's update host to a local HTTPS server; the
user's server is plain HTTP on 127.0.0.1, which counts as localhost.
--component-updater=fast-update makes the first check come within seconds.

Widevine waits for the first page that asks for it (the EME API), then
downloads; Linux loads it at the next start, and that tab offers a restart.
Another key system, or chrome://media-internals, doesn't count. While the DRM
row is On request, the page's tab offers Widevine first.
"""

import json
import subprocess
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from harness import BrowserTest, Server, wait_for

GOOGLE_HOST = 'update.googleapis.com'
GOOGLE_PATH = '/service/update2/json'
CRLSET = 'hfnkpimlhhgieaddgfemjhofmfblmnib'
PKI_METADATA = 'efniojlnjndmcbiieegkicadnoecjjef'
WIDEVINE = 'oimompecagnajdejgnnjijobebaeigek'
ROWS = ('certificates', 'drm', 'extensions', 'content_blocker', 'dictionaries')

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

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-traffic-'))
        reply = (200, {'Content-Type': 'application/json'}, NO_UPDATE)
        cls.google = Server({GOOGLE_PATH: reply}, tls=certificate(cls.folder, GOOGLE_HOST))
        cls.own = Server({'/com': reply, '/connectivitycheck': (204, {}, b'')})
        cls.browser_args = (
            f'--host-resolver-rules=MAP {GOOGLE_HOST} 127.0.0.1:{cls.google.port}',
            '--ignore-certificate-errors', '--component-updater=fast-update')
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.google.stop()
        cls.own.stop()

    def restart_with(self, traffic):
        """Restarts the browser with Local State's browser_traffic prefs set,
        setup finished."""
        self.browser.quit()
        path = self.browser.profile / 'Local State'
        state = json.loads(path.read_text())
        state['browser_traffic'] = {'setup_finished': True, **traffic}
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

    def test_no_component_server_flag(self):
        # Helium's flag sets a URL that nothing reads here (#170); its update
        # server flag beside it stays.
        page = self.browser.new_tab('chrome://flags')
        wait_for(lambda: page.eval("!!customElements.get('flags-app')"), what='the flags page')
        names = page.eval(
            "import('chrome://resources/js/cr.js').then(cr => "
            "cr.sendWithPromise('requestExperimentalFeatures')).then(d => "
            "[...d.supportedFeatures, ...d.unsupportedFeatures].map(f => f.internal_name))")
        self.assertIn('custom-update-server-url', names)
        self.assertNotIn('custom-component-server-url', names)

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
        self.assertEqual(names[:6], [*ROWS, 'bangs'])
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
            **{row: {'route': 1} for row in ROWS}})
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

    def wait_for_certificates(self):
        """Waits for the certificate components' first check: the component
        updater is running."""
        wait_for(lambda: any(CRLSET.encode() in body for body in self.google.posts),
                 timeout=120, what="the certificate components' check")


class DrmOnDemandTest(DrmTest):

    def test_widevine_waits_for_a_page(self):
        self.wait_for_certificates()
        # Widevine's row used to be checked with them, in the same second.
        time.sleep(10)
        self.assertFalse(self.widevine_checked())
        page = self.ask_for_drm()
        wait_for(self.widevine_checked, timeout=60,
                 what="Widevine's check once the page asked")
        # Google's stand-in has no update: the page learns there's no Widevine.
        self.assertEqual(wait_for(lambda: page.eval('window.drm'), what='the answer'),
                         'NotSupportedError')


class DrmOtherKeySystemsTest(DrmTest):

    def test_clear_key_and_media_internals_dont_count(self):
        self.wait_for_certificates()
        page = self.browser.new_tab(f'http://127.0.0.1:{self.site.port}/clearkey.html')
        wait_for(lambda: page.eval('window.drm'), what='the answer')
        # It lists the key systems, which it asks the CDM registry for.
        self.browser.new_tab('chrome://media-internals/#cdms')
        time.sleep(20)
        self.assertFalse(self.widevine_checked())


class DrmOnRequestTest(DrmTest):

    def test_page_offers_widevine(self):
        self.restart_with({'drm': {'download': 1}})
        self.wait_for_certificates()
        page = self.ask_for_drm()
        button = self.browser.wait_view(
            'MdTextButton', timeout=30, match=lambda v: v['Text'] == 'Download')
        # Linux answers at once: no Widevine yet.
        self.assertEqual(wait_for(lambda: page.eval('window.drm'), what='the answer'),
                         'NotSupportedError')
        time.sleep(10)
        self.assertFalse(self.widevine_checked())
        self.browser.click_view(button)
        wait_for(self.widevine_checked, timeout=60, what="Widevine's check after Download")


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

    def test_page_gets_widevine_after_a_restart(self):
        self.ask_for_drm()
        wait_for(lambda: self.forwarded, timeout=60, what="Widevine's check")
        if not self.forwarded[0]:
            self.skipTest("Google's update server is unreachable")
        wait_for(lambda: list((self.browser.profile / 'WidevineCdm').glob('*/manifest.json')),
                 timeout=300, what='Widevine downloaded and installed')
        self.browser.wait_view('MdTextButton', timeout=30,
                               match=lambda v: v['Text'] == 'Restart')
        # An Incognito window opened since the notice showed: the restart
        # first warns that it won't come back. The new window goes below the
        # notice, which a click must reach.
        before = {t['id'] for t in self.browser.targets()}
        self.browser.key('ctrl+shift+n')
        incognito = wait_for(lambda: next((t for t in self.browser.targets()
                                           if t['type'] == 'page' and t['id'] not in before),
                                          None), what='the Incognito window')
        window = self.browser.browser_call('Browser.getWindowForTarget',
                                           targetId=incognito['id'])['windowId']
        self.browser.browser_call('Browser.setWindowBounds', windowId=window,
                                  bounds={'windowState': 'normal'})
        self.browser.browser_call('Browser.setWindowBounds', windowId=window,
                                  bounds={'left': 0, 'top': 600, 'width': 1300, 'height': 300})
        wait_for(lambda: self.browser.browser_call('Browser.getWindowBounds', windowId=window)
                 ['bounds']['top'] == 600, what='the Incognito window moved')

        def restart_buttons():
            return [v for v in self.browser.views('MdTextButton', Text='Restart') if v.visible]

        def warned():
            return (len(restart_buttons()) == 1
                    and any('Incognito windows close' in v.props.get('Text', '')
                            for v in self.browser.views('Label') if v.visible))

        self.browser.click_view(restart_buttons()[0])
        button = self.browser.wait_settled(lambda: warned() and restart_buttons()[0],
                                           timeout=30, what="the notice's Incognito warning")
        self.browser.click_view(button)
        self.browser.follow_relaunch()
        page = self.browser.page('/drm.html', timeout=60)
        self.assertEqual(wait_for(lambda: page.eval('window.drm'), what='the answer'),
                         'granted')


if __name__ == '__main__':
    unittest.main()
