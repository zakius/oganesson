"""Firefox's toolkit/components/extensions/test/mochitest/test_ext_identity.html.

Use the real redirect domain, mapped to a second local TLS server, and an
installed test-signed XPI. The provider knows only Firefox's registered URL.
The MV3 test delays the response as in Firefox. Gecko's 100 ms idle pref has
no equivalent here, so that case doesn't establish suspension timing.
"""
import json
import tempfile
import time
from pathlib import Path

from extension_test_utils import JS
from firefox import head_updates
from harness import Server, wait_for, zipped
from test_browser_traffic import certificate

ID = 'identity@mozilla.org'
HASH = '35b64b676900f491c00e7f618d43f7040e88422e'
BASE = f'https://{HASH}.extensions.allizom.org/'
CALLBACK = BASE + 'identity_cb'
OTHER = 'https://' + '0' * 40 + '.extensions.allizom.org/'
LOOPBACK = f'http://127.0.0.1/mozoauth2/{HASH}'
HTML = {'Content-Type': 'text/html', 'Cache-Control': 'no-store'}
PAGE = b'''<!doctype html><body><form method="post" action="/post"></form><script>
onload = async () => {
  const end = new URL(new URL(location).searchParams.get("redirect_uri"));
  if (location.pathname == "/unrelated") {
    const unrelated = new URL(end);
    unrelated.searchParams.set("shouldIgnoreRequest", "");
    unrelated.searchParams.set("access_token", "unrelated_window");
    const popup = open(unrelated, "", "popup");
    if (!popup) throw Error("popup blocked");
    for (let i = 0; i < 50; i++) {
      try { void popup.location.href; } catch { break; }
      await new Promise(resolve => setTimeout(resolve, 50));
    }
    popup.close();
    for (const tag of ["iframe", "img"]) {
      unrelated.searchParams.set("access_token", tag);
      const el = document.createElement(tag);
      const done = new Promise(resolve => el.onload = el.onerror = resolve);
      el.src = unrelated;
      document.body.append(el);
      await done;
    }
  }
  if (location.pathname == "/form") return document.forms[0].submit();
  end.searchParams.set("access_token", "here ya go");
  location.href = end;
};
</script>'''


def redirect(url, status=302):
    return status, {'Location': url, 'Cache-Control': 'no-store'}, b''


def delayed(headers):
    time.sleep(.2)
    return redirect(CALLBACK + '?access_token=here+ya+go')


class IdentityTest(head_updates.UpdateTest):
    browser_args = (*head_updates.UpdateTest.browser_args, '--disable-popup-blocking')

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.sink = Server({}, tls=certificate(Path(folder.name), 'extensions.allizom.org'))
        cls.addClassCleanup(cls.sink.stop)
        # A preconnect performs a TLS handshake without sending an HTTP
        # request. Record ClientHello even if the peer disconnects right away.
        cls.handshakes = []
        cls.sink.httpd.socket.context.sni_callback = (
            lambda sock, host, context: cls.handshakes.append(host))
        cls.host_rules = (f'MAP *.allizom.org 127.0.0.1:{cls.sink.port}',)
        super().setUpClass()
        cls.updates.routes.update({
            '/auto': redirect(CALLBACK + '?access_token=here+ya+go'),
            '/default': redirect(BASE + '?access_token=here+ya+go'),
            '/chain': redirect('https://example.com/auto', 307),
            '/delay': delayed,
            '/login': (200, HTML, b'Please sign in'),
            '/cancel': (200, HTML, b'''<!doctype html><script>
                const uri = new URL(location).searchParams.get("redirect_uri");
                onpagehide = () => navigator.sendBeacon(uri, "cancelled");
                </script>'''),
            '/oauth': (200, {**HTML, 'Link': f'<{BASE}>; rel=preconnect'}, PAGE),
            '/unrelated': (200, HTML, PAGE),
            '/form': (200, HTML, PAGE),
            '/post': redirect(CALLBACK + '?access_token=here+ya+go', 303),
            '/wrong': redirect(OTHER + '?access_token=wrong'),
        })

    def run_addon(self, code, *args, version=2, permissions=('identity', 'webRequest'),
                  cancel=False):
        extension = self.load_extension(manifest={
            'manifest_version': version,
            'browser_specific_settings': {'gecko': {'id': ID}},
            'permissions': list(permissions),
            'host_permissions': ['https://example.com/*', 'https://*.allizom.org/*'],
        }, background=JS('''async function test(...args) {
          try { await (async () => {
        ''' + code + '''
          })(); } catch (e) { browser.test.fail(e.message); }
          browser.test.sendMessage("done");
        }''', *map(json.dumps, args)))
        self.install(extension)
        if cancel:
            popup = wait_for(lambda: next((t for t in self.browser.targets()
                                          if t['url'].startswith('https://example.com/cancel')), None),
                             what='the sign-in window')
            self.browser.pipe_call('Target.closeTarget', targetId=popup['id'])
        extension.await_message('done', timeout=10)
        extension.unload()
        self.assertEqual(self.sink.requests, [], 'a callback reached the network')
        self.assertEqual(self.handshakes, [], 'a callback host saw a TLS handshake')

    def test_noPermission(self):
        self.run_addon('browser.test.assertEq(undefined, browser.identity);', permissions=())

    def test_getRedirectURL(self):
        self.run_addon('''
          const {getRedirectURL} = browser.identity;
          browser.test.assertEq(args[0], getRedirectURL());
          browser.test.assertEq(args[0], getRedirectURL(""));
          browser.test.assertEq(args[0] + "foobar", getRedirectURL("foobar"));
          browser.test.assertEq(args[0] + "callback", getRedirectURL("/callback"));
          browser.test.assertEq(args[0] + "/other.test/%3Fx%23y", getRedirectURL("//other.test/?x#y"));
        ''', BASE)

    def test_badAuthURI(self):
        self.run_addon('''
          for (const url of ["foobar", "about:addons", "about:blank", "ftp://example.com/"]) {
            browser.test.assertThrows(() => browser.identity.launchWebAuthFlow({interactive:true, url}),
                                      /Type error for parameter details/, "details.url is invalid");
          }
        ''')

    def test_badRequestURI(self):
        self.run_addon('''
          for (const uri of ["badrobot}", "https://somesite.com", ...args]) {
            const url = "https://example.com/login?redirect_uri=" + encodeURIComponent(uri);
            await browser.test.assertRejects(browser.identity.launchWebAuthFlow({interactive:true, url}),
                uri === "badrobot}" ? "redirect_uri is invalid" : "redirect_uri not allowed");
          }
        ''', OTHER, BASE.replace('.org/', '.org.evil.test/'), BASE.replace('https:', 'http:'),
           BASE.replace('.org/', '.org:8443/'), LOOPBACK[:-1] + '0')

    def flow(self, path, interactive=False, version=2):
        self.run_addon('''
          const [path, interactive, expected] = args;
          const redirect = browser.identity.getRedirectURL(path === "default" ? undefined : "identity_cb");
          browser.test.assertEq(expected, redirect, "expected redirect uri matches hash");
          if (redirect !== expected) return;
          const url = "https://example.com/" + path +
              (path === "default" ? "" : "?redirect_uri=" + encodeURIComponent(redirect));
          function watch(details) {
            if (!details.url.includes("shouldIgnoreRequest"))
              browser.test.fail("onBeforeRequest for redirect: " + details.url);
          }
          browser.webRequest.onBeforeRequest.addListener(watch, {urls: ["https://*.allizom.org/*"]});
          const result = browser.identity.launchWebAuthFlow({interactive, url});
          if (path === "login") {
            await browser.test.assertRejects(result, "Requires user interaction");
          } else {
            const actual = new URL(await result);
            browser.test.assertTrue(actual.href.startsWith(expected));
            browser.test.assertEq("here ya go", actual.searchParams.get("access_token"));
          }
          browser.webRequest.onBeforeRequest.removeListener(watch);
        ''', path, interactive, BASE if path == 'default' else CALLBACK, version=version)

    def test_autoRedirect(self):
        self.flow('auto')

    def test_autoRedirect_noRedirectURI(self):
        self.flow('default')

    def test_noRedirect(self):
        self.flow('login')

    def test_requires_interaction(self):
        self.run_addon('''
          const url = "https://example.com/login?redirect_uri=" + browser.identity.getRedirectURL("redirect");
          await browser.test.assertRejects(browser.identity.launchWebAuthFlow({interactive:false, url}),
                                           "Requires user interaction");
        ''')

    def test_interaction(self):
        self.flow('oauth', True)

    def test_auto303Redirect(self):
        self.flow('form', True)
        self.assertIn('/post', self.updates.bodies)

    def test_ignore_unrelated_requests_with_redirect_uri(self):
        self.flow('unrelated', True)

    def test_loopbackRedirectURI(self):
        self.run_addon('''
          for (const uri of args) {
            const url = "https://example.com/oauth?redirect_uri=" + encodeURIComponent(uri);
            const actual = await browser.identity.launchWebAuthFlow({interactive:true, url});
            browser.test.assertTrue(actual.startsWith(uri));
          }
        ''', LOOPBACK, LOOPBACK + "/callback?state=123")

    def test_idle_suspend(self):
        self.flow('delay', version=3)

    def test_redirect_chain(self):
        self.flow('chain')

    def test_wrong_callback(self):
        self.run_addon('''
          const url = "https://example.com/wrong";
          await browser.test.assertRejects(browser.identity.launchWebAuthFlow({url}), /./);
        ''')

    def test_cancel(self):
        self.run_addon('''
          const url = "https://example.com/cancel?redirect_uri=" + encodeURIComponent(args[0]);
          await browser.test.assertRejects(browser.identity.launchWebAuthFlow({interactive:true, url}),
                                           "User cancelled or denied access.");
        ''', CALLBACK, cancel=True)

    def test_unsigned(self):
        self.serve_xpi = lambda path, files: self.updates.routes.update(
            {path: (200, head_updates.XPI, zipped(files))})
        self.run_addon('''
          const url = "https://example.com/auto";
          await browser.test.assertRejects(browser.identity.launchWebAuthFlow({url}), /signed/);
        ''')
