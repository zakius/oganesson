"""Privacy defaults that break nothing (zakius/tennessine#71), as tennessine
has them.

Accept-Language and navigator.languages name only the first of the user's
languages (Helium's reduce-accept-language-headers), for a page and its
images. A referrer to another origin is trimmed to its origin, whatever the
page's referrer policy (dubna/patches/referrer-trim.patch): here a page that
asks for unsafe-url, for its images, for one redirected to another origin, for
a link it follows, and for an image whose whole referrer DevTools' Fetch puts
back, which the browser trims rather than fails. WebRTC shows the local
address by default, as in Chromium, as a .local name, so two peer connections
on this machine connect; the privacy opt-in that hides it leaves a page no
host candidate. What #71 asks that Helium and ungoogled-chromium already have
is off in a fresh profile: metrics and crash reports, network prediction,
hyperlink auditing, Safe Browsing's extended reporting (Helium builds
without Safe Browsing) and the privacy sandbox's ad APIs. uBlock Origin is "Installed by default" in
chrome://extensions, without Helium's "Helium component" badge
(dubna/patches/ublock-lists.patch).
"""

import json
import unittest

from harness import UBO, BrowserTest, Server, wait_for

HTML = {'Content-Type': 'text/html'}
PNG = {'Content-Type': 'image/png'}
# Two peer connections in one page: their candidates' types and addresses, and
# whether a data channel between them opens within 10 s.
PEERS = """(async () => {
  const a = new RTCPeerConnection(), b = new RTCPeerConnection();
  const candidates = [];
  a.onicecandidate = e => { if (e.candidate) { candidates.push([e.candidate.type, e.candidate.address]); b.addIceCandidate(e.candidate); } };
  b.onicecandidate = e => { if (e.candidate) a.addIceCandidate(e.candidate); };
  const channel = a.createDataChannel('x');
  const opened = new Promise(done => channel.onopen = () => done(true));
  await a.setLocalDescription(await a.createOffer());
  await b.setRemoteDescription(a.localDescription);
  await b.setLocalDescription(await b.createAnswer());
  await a.setRemoteDescription(b.localDescription);
  const open = await Promise.race([opened, new Promise(done => setTimeout(() => done(false), 10000))]);
  a.close();
  b.close();
  return {candidates, open};
})()"""


def pref(prefs, name):
    """The value of pref `name` in chrome://prefs-internals' or
    chrome://local-state's JSON."""
    for key in name.split('.'):
        prefs = prefs.get(key, {})
    return prefs.get('value')


class PrivacyDefaultsTest(BrowserTest):
    prefs = {'intl': {'accept_languages': 'pl,en-US,en'}}
    # chrome://local-state is an internal debugging page, off by default.
    local_state = {'internal_only_uis_enabled': True}
    wait_ubo = True

    def setUp(self):
        self.site = Server({'/': (200, HTML, b'<title>site</title>')})
        self.other = Server({'/img': (200, PNG, b''), '/redirected': (200, PNG, b''),
                             '/devtools': (200, PNG, b''),
                             '/next': (200, HTML, b'<title>next</title>')})
        self.addCleanup(self.site.stop)
        self.addCleanup(self.other.stop)

    def open(self, url, title):
        page = self.browser.new_tab(url)
        self.addCleanup(self.browser.close_target, page)
        wait_for(lambda: page.eval('document.title') == title, what=title)
        return page

    def test_accept_language_names_only_the_first_language(self):
        self.site.routes['/same'] = (200, PNG, b'')
        self.site.routes['/page'] = (200, HTML, b'<title>page</title><img src="/same">')
        page = self.open(self.site.url('/page'), 'page')
        wait_for(lambda: '/same' in self.site.headers, what='the image')
        self.assertEqual(self.site.headers['/page'].get('Accept-Language'), 'pl')
        self.assertEqual(self.site.headers['/same'].get('Accept-Language'), 'pl', 'the image')
        self.assertEqual(page.eval('navigator.languages'), ['pl'])

    def test_cross_origin_referrer_is_trimmed_to_its_origin(self):
        other = self.other.url('/img', host='localhost')
        self.site.routes['/same'] = (200, PNG, b'')
        self.site.routes['/redirect'] = (
            302, {'Location': self.other.url('/redirected', host='localhost')}, b'')
        self.site.routes['/page'] = (200, HTML, f'''<title>page</title>
            <meta name="referrer" content="unsafe-url">
            <img src="/same"><img src="{other}"><img src="/redirect">
            <a href="{self.other.url('/next', host='localhost')}">next</a>'''.encode())
        url = self.site.url('/page?secret=1')
        page = self.open(url, 'page')
        wait_for(lambda: '/same' in self.site.headers
                 and {'/img', '/redirected'} <= self.other.headers.keys(), what='the images')
        # The same origin still gets the whole address.
        self.assertEqual(self.site.headers['/same']['Referer'], url)
        self.assertEqual(self.site.headers['/redirect']['Referer'], url)
        origin = self.site.url('/')
        self.assertEqual(self.other.headers['/img']['Referer'], origin)
        self.assertEqual(self.other.headers['/redirected']['Referer'], origin, 'after the redirect')
        page.eval('document.querySelector("a").click()')
        wait_for(lambda: '/next' in self.other.headers, what='the link')
        self.assertEqual(self.other.headers['/next']['Referer'], origin)
        wait_for(lambda: page.eval('document.title') == 'next', what='the next page')
        self.assertEqual(page.eval('document.referrer'), origin)

    def test_whole_referrer_from_devtools_is_trimmed(self):
        """Fetch.continueRequest sets the referrer as browser code does, past
        Blink: the network service trims it at the start too, where without
        that the request would fail (ERR_BLOCKED_BY_CLIENT)."""
        self.site.routes['/page'] = (200, HTML, b'<title>page</title>'
                                     b'<meta name="referrer" content="unsafe-url">')
        url = self.site.url('/page?secret=1')
        page = self.open(url, 'page')
        page.call('Fetch.enable', patterns=[{'urlPattern': '*/devtools'}])
        page.eval(f"new Image().src = {json.dumps(self.other.url('/devtools', host='localhost'))}")
        paused = None
        while not paused:
            paused = next((e for e in page.events if e['method'] == 'Fetch.requestPaused'), None)
            if not paused:
                message = json.loads(page.ws.recv())
                if 'method' in message:
                    page.events.append(message)
        headers = [{'name': name, 'value': value}
                   for name, value in paused['params']['request']['headers'].items()
                   if name.lower() != 'referer']
        page.call('Fetch.continueRequest', requestId=paused['params']['requestId'],
                  headers=[*headers, {'name': 'Referer', 'value': url}])
        wait_for(lambda: '/devtools' in self.other.headers, what='the image')
        self.assertEqual(self.other.headers['/devtools']['Referer'], self.site.url('/'))

    def test_webrtc_connects_within_this_machine(self):
        page = self.open(self.site.url('/'), 'site')
        result = page.eval(PEERS)
        hosts = [address for kind, address in result['candidates'] if kind == 'host']
        self.assertTrue(hosts, json.dumps(result))
        self.assertTrue(all(address.endswith('.local') for address in hosts), json.dumps(result))
        self.assertTrue(result['open'], json.dumps(result))

    def test_reporting_prediction_and_ad_apis_are_off(self):
        prefs = self.browser.profile_prefs()
        expected = {
            # NETWORK_PREDICTION_NEVER: no preconnects, prefetches or DNS ahead.
            'net.network_prediction_options': 2,
            'enable_a_ping': False,
            # Not registered: Helium builds without Safe Browsing
            # (safe_browsing_mode=0), so it has no extended reporting either.
            # tennessine, which builds it, reads this name as False.
            'safebrowsing.scout_reporting_enabled': None,
            'privacy_sandbox.m1.topics_enabled': False,
            'privacy_sandbox.m1.fledge_enabled': False,
            'privacy_sandbox.m1.ad_measurement_enabled': False,
        }
        self.assertEqual({name: pref(prefs, name) for name in expected}, expected)
        page = self.browser.new_tab('chrome://local-state')
        try:
            text = wait_for(lambda: page.eval(
                "(t => t.startsWith('{') && t)"
                "(document.getElementById('content')?.textContent.trim() || '')"),
                what='Local State')
        finally:
            self.browser.close_target(page)
        local_state = json.loads(text)
        self.assertIs(pref(local_state, 'user_experience_metrics.reporting_enabled'), False)
        # helium::CrashReportingMode::kDisabled.
        self.assertEqual(pref(local_state, 'helium.crash_reporting.mode'), -1)

    def test_ublock_origin_is_installed_by_default(self):
        info = self.browser.extension_info(UBO)
        self.assertEqual(info['location'], 'INSTALLED_BY_DEFAULT')
        self.assertNotIn('locationText', info)


class WebRtcHiddenTest(BrowserTest):
    """The privacy opt-in: WebRTC sees only the public address, so a page
    gets no host candidate."""
    prefs = {'webrtc': {'ip_handling_policy': 'default_public_interface_only'}}

    def test_no_host_candidate(self):
        site = Server({'/': (200, HTML, b'<title>site</title>')})
        self.addCleanup(site.stop)
        page = self.browser.new_tab(site.url('/'))
        self.addCleanup(self.browser.close_target, page)
        wait_for(lambda: page.eval('document.title') == 'site', what='the page')
        candidates = page.eval(PEERS)['candidates']
        self.assertNotIn('host', [kind for kind, _ in candidates], candidates)


if __name__ == '__main__':
    unittest.main()
