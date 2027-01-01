"""The cross-origin requests of content scripts (dubna#144). A Firefox add-on's
with Manifest V2 fetch() and XMLHttpRequest from the hosts that the add-on has
permission for, with the user's cookies, as in Firefox. Every other request
stays under CORS: those to other hosts, the page's own, and those of Manifest
V3 add-ons, of user scripts and of Chrome extensions."""

import json
import unittest

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_contentscript
from harness import Page, wait_for
from test_compromised_renderer import overwrite, web_renderers

HTML = {'Content-Type': 'text/html; charset=utf-8'}
CORS = {'Access-Control-Allow-Origin': 'http://page.test'}

# Requests that a page asks a script for with an "ask" event: the answer comes
# as an event too, with the HTTP status, the response's type and its text, or
# "refused".
ANSWER = '''
  const requests = {
    async fetch(url, options) {
      const response = await fetch(url, options);
      return {status: response.status, type: response.type, text: await response.text()};
    },
    xhr(url) {
      return new Promise((resolve, reject) => {
        const request = new XMLHttpRequest();
        request.open("GET", url);
        request.onload = () => resolve({status: request.status, text: request.responseText});
        request.onerror = reject;
        request.send();
      });
    },
  };
  addEventListener("ask-" + name, async ({detail}) => {
    const {how, url, options} = JSON.parse(detail);
    const answer = await requests[how](url, options).catch(() => "refused");
    dispatchEvent(new CustomEvent("answer-" + name, {detail: JSON.stringify(answer)}));
  });
  document.documentElement.setAttribute("ready-" + name, "");
'''


def answers(name):
    """A script that answers the requests asked of `name`."""
    return f'(name => {{{ANSWER}}})({json.dumps(name)});'


def echo(headers):
    return (200, {'Content-Type': 'text/plain'}, headers.get('Cookie', '').encode())


def redirect(url, headers=None):
    return (302, {'Location': url, **(headers or {})}, b'')


def set_cookies(value):
    """Cookies with `value`, one for each of SameSite's kinds."""
    return (200, {**HTML, 'Set-Cookie': [f'none={value}; SameSite=None; Secure', f'plain={value}',
                                         f'lax={value}; SameSite=Lax',
                                         f'strict={value}; SameSite=Strict']}, b'')


class RequestsTest(FirefoxTest):
    """The pages are of page.test. The add-ons have permission for
    allowed.test, and none for other.test."""

    hosts = ('page.test', 'allowed.test', 'other.test', 'optional.test')
    # So that the test's servers set and get Secure cookies.
    browser_args = (*FirefoxTest.browser_args, '--unsafely-treat-insecure-origin-as-secure='
                    + ','.join(f'http://{host}' for host in hosts))
    routes = {
        '/page': (200, HTML, b'<!DOCTYPE html><body>page'),
        '/policy': (200, {**HTML, 'Content-Security-Policy': "connect-src 'self'"},
                    b'<!DOCTYPE html><body>page'),
        '/frame': (200, HTML, b'<!DOCTYPE html><iframe src="http://page.test/page"></iframe>'),
        '/to-page': redirect('http://page.test/echo'),
        '/set-normal': set_cookies('normal'),
        '/set-private': set_cookies('private'),
        '/set-container': set_cookies('container'),
        '/echo': echo,
        '/json': (200, {'Content-Type': 'application/json'}, b'{"secret": 1}'),
        '/cors': lambda headers: (200, {'Content-Type': 'text/plain', **CORS},
                                  headers.get('Origin', '').encode()),
        '/to-allowed': redirect('http://allowed.test/echo'),
        '/to-other': redirect('http://other.test/other'),
        '/other': echo,
        '/cached': lambda headers: (200, {'Content-Type': 'text/plain', 'Access-Control-Allow-Origin': '*',
                                          'Cache-Control': 'max-age=600'},
                                    headers.get('Cookie', '').encode()),
        '/cors-to-allowed': redirect('http://allowed.test/echo', CORS),
    }

    def add_on(self, permissions=('http://allowed.test/*',), name='script', background=None,
               incognito_override=None, **manifest):
        """An add-on whose content script answers on page.test's pages."""
        return self.load_extension(
            manifest={
                'permissions': list(permissions),
                'content_scripts': [{'matches': ['http://page.test/*'], 'js': ['content.js'],
                                     'run_at': 'document_start', 'all_frames': True}],
                **manifest,
            },
            background=background,
            files={'content.js': answers(name)},
            incognito_override=incognito_override)

    def ask(self, page, url, how='fetch', name='script', **options):
        """What the script `name` of the page gets for a request to `url`."""
        request = json.dumps({'how': how, 'url': url, 'options': options})
        return json.loads(page.eval(f'''new Promise(resolve => {{
            addEventListener("answer-{name}", event => resolve(event.detail), {{once: true}});
            dispatchEvent(new CustomEvent("ask-{name}", {{detail: {json.dumps(request)}}}));
        }})'''))

    def assert_allowed(self, page, url='http://allowed.test/echo', **ask):
        self.assertEqual(self.ask(page, url, **ask), {'status': 200, 'type': 'basic', 'text': ''})

    def assert_refused(self, page, url='http://allowed.test/echo', **ask):
        self.assertEqual(self.ask(page, url, **ask), 'refused')

    def assert_gone(self, page, url='http://allowed.test/echo', name='script'):
        """The script `name` no longer answers, and sends no request."""
        before = len(self.server.requests)
        request = json.dumps({'how': 'fetch', 'url': url, 'options': {}})
        self.assertIsNone(page.eval(f'''new Promise(resolve => {{
            addEventListener("answer-{name}", event => resolve(event.detail), {{once: true}});
            dispatchEvent(new CustomEvent("ask-{name}", {{detail: {json.dumps(request)}}}));
            setTimeout(resolve, 1000, null);
        }})'''))
        self.assertNotIn('/echo', self.server.requests[before:])

    def open_page(self, path='/page', name='script'):
        page = self.open_tab(f'http://page.test{path}')
        self.wait_ready(page, name)
        return page

    def wait_ready(self, page, name='script'):
        wait_for(lambda: page.eval(f'document.documentElement?.hasAttribute("ready-{name}")'),
                 what=f'the script "{name}"')


class ContentScriptRequestsTest(RequestsTest):

    def test_hosts(self):
        self.add_on().startup()
        page = self.open_page()
        self.assert_allowed(page)
        self.assertEqual(self.ask(page, 'http://allowed.test/echo', 'xhr'), {'status': 200, 'text': ''})
        self.assertNotIn('Origin', self.server.headers['/echo'])
        for how in ('fetch', 'xhr'):
            self.assert_refused(page, 'http://other.test/echo', how=how)
            # CORS works as for the page itself.
            answer = self.ask(page, 'http://other.test/cors', how)
            self.assertEqual(answer['text'], 'http://page.test')

    def test_content_script_matches_are_no_permission(self):
        self.add_on(content_scripts=[{'matches': ['http://page.test/*', 'http://other.test/*'],
                                      'js': ['content.js'], 'run_at': 'document_start'}]).startup()
        page = self.open_page()
        self.assert_allowed(page)
        self.assert_refused(page, 'http://other.test/echo')

    def test_redirects(self):
        self.add_on().startup()
        page = self.open_page()
        self.assert_refused(page, 'http://allowed.test/to-other')
        self.assert_refused(page, 'http://other.test/to-allowed')
        self.assert_allowed(page, 'http://page.test/to-allowed')
        self.assert_allowed(page, 'http://allowed.test/to-allowed')
        # As in Firefox, a request that went through CORS stays under it.
        self.assert_refused(page, 'http://other.test/cors-to-allowed')

    def test_page_and_its_policy(self):
        self.add_on().startup()
        page = self.open_page('/policy')
        page.eval(answers('page'))
        self.assert_allowed(page)
        self.assert_refused(page, name='page')
        page = self.open_page()
        page.eval(answers('page'))
        self.assert_refused(page, name='page')

    def test_no_cors_stays_opaque_and_blocked(self):
        """The body of a no-cors response that the page may not read doesn't
        reach the page's process (Opaque Response Blocking), so a compromised
        one can't read it either."""
        self.add_on().startup()
        page = self.open_page()
        page.call('Network.enable')
        self.ask(page, 'http://other.test/json', mode='no-cors')
        page.eval(answers('page'))
        self.ask(page, 'http://other.test/json?page', name='page', mode='no-cors')
        bodies = {}
        for event in list(page.events):
            if event['method'] != 'Network.responseReceived':
                continue
            event = event['params']
            try:
                body = page.call('Network.getResponseBody', requestId=event['requestId'])['body']
            except RuntimeError as error:
                body = str(error)
            bodies[event['response']['url']] = body
        for url in ('http://other.test/json', 'http://other.test/json?page'):
            self.assertIn(url, bodies)
        self.assertNotIn('secret', str(bodies))


class BlockedCookiesTest(RequestsTest):
    """The user's own block of a site's cookies holds."""

    # Blocked on page.test alone, so that the site can set them in a tab.
    prefs = {'profile': {'content_settings': {'exceptions': {'cookies': {
        '[*.]allowed.test,[*.]page.test': {'setting': 2}}}}}}

    def test_blocked_site(self):
        self.add_on().startup()
        page = self.open_tab('http://allowed.test/set-normal')
        self.assertIn('none=normal', page.eval('document.cookie'))
        self.assert_allowed(self.open_page(), credentials='include')


class OtherScriptsRequestsTest(RequestsTest):
    """Scripts that stay under CORS, and scripts that start late."""

    def test_manifest_v3(self):
        self.add_on(permissions=[], manifest_version=3, granted_host_permissions=True,
                    host_permissions=['http://allowed.test/*', 'http://page.test/*']).startup()
        self.assert_refused(self.open_page())

    def test_chrome_extension(self):
        folder = self.browser.root / 'chrome-extension'
        folder.mkdir()
        (folder / 'manifest.json').write_text(json.dumps({
            'manifest_version': 2, 'name': 'Chrome extension', 'version': '1',
            'permissions': ['http://allowed.test/*'],
            'content_scripts': [{'matches': ['http://page.test/*'], 'js': ['content.js']}]}))
        (folder / 'content.js').write_text(answers('chrome'))
        loaded = self.browser.pipe_call('Extensions.loadUnpacked', path=str(folder))['id']
        try:
            self.assert_refused(self.open_page(name='chrome'), name='chrome')
        finally:
            self.browser.pipe_call('Extensions.uninstall', id=loaded)

    def test_user_script(self):
        """Firefox runs Manifest V2's user scripts as the page."""
        extension = self.add_on(
            permissions=['http://allowed.test/*', 'http://page.test/*'],
            user_scripts={},
            background=JS('''async function background() {
              await browser.userScripts.register({
                js: [{file: "/user.js"}], matches: ["http://page.test/*"], runAt: "document_start"});
              browser.test.sendMessage("registered");
            }'''))
        extension.files['user.js'] = answers('user')
        extension.startup()
        extension.await_message('registered')
        page = self.open_page(name='user')
        self.assert_allowed(page)
        self.assert_refused(page, name='user')


class RequestPermissionsTest(RequestsTest):
    """What gives and takes the permission for a host."""

    def test_optional_permission(self):
        """A permission counts from its grant to its removal, in an open page."""
        extension = self.add_on(
            optional_permissions=['http://optional.test/*'],
            background=JS('''function background() {
              browser.test.onMessage.addListener(async what => {
                await browser.permissions[what]({origins: ["http://optional.test/*"]});
                browser.test.sendMessage("done");
              });
            }'''))
        extension.startup()
        page = self.open_page()
        url = 'http://optional.test/echo'
        self.assert_refused(page, url)
        self.send_message_with_user_input(extension, 'done', 'request')
        self.assert_allowed(page, url)
        extension.send_message('remove')
        extension.await_message('done')
        self.assert_refused(page, url)
        self.assert_allowed(page)

    def test_active_tab_is_no_permission(self):
        """A click on the add-on's button opens the tab's site to it, not the
        requests to that site from other pages."""
        extension = self.add_on(
            permissions=['activeTab', 'http://allowed.test/*'], browser_action={},
            background=JS('''function background() {
              browser.browserAction.onClicked.addListener(async () => {
                const [ran] = await browser.tabs.executeScript({code: "location.host"});
                browser.test.sendMessage("clicked", ran);
              });
            }'''))
        extension.startup()
        page = self.open_tab('http://other.test/frame')
        frame = Page(wait_for(lambda: next(
            (target for target in self.browser.targets()
             if target['type'] == 'iframe' and target['url'] == 'http://page.test/page'), None),
            what='the frame'))
        self.wait_ready(frame)
        button = self.browser.toolbar_button(extension.id)
        page.call('Page.bringToFront')
        self.browser.click_view(button)
        self.assertEqual(extension.await_message('clicked'), 'other.test')
        self.assert_allowed(frame)
        self.assert_refused(frame, 'http://other.test/echo')
        self.browser.close_target(page)

    def test_scripts_that_come_later(self):
        """tabs.executeScript(), contentScripts.register() and an add-on that
        starts while the page is open."""
        page = self.open_tab('http://page.test/page')
        self.add_on().startup()
        self.wait_ready(page)
        self.assert_allowed(page)
        extension = self.add_on(
            permissions=['http://allowed.test/*', 'http://page.test/*'], content_scripts=[],
            background=JS('''function background() {
              browser.test.onMessage.addListener(async () => {
                await browser.tabs.executeScript({file: "/later.js"});
                await browser.contentScripts.register(
                    {js: [{file: "/registered.js"}], matches: ["http://page.test/*"]});
                browser.test.sendMessage("done");
              });
            }'''))
        extension.files.update({'later.js': answers('later'), 'registered.js': answers('registered')})
        extension.startup()
        page = self.open_tab('http://page.test/page')
        extension.send_message('run')
        extension.await_message('done')
        self.assert_allowed(page, name='later')
        self.assert_allowed(self.open_page(name='registered'), name='registered')

    def test_add_on_goes(self):
        """The scripts end in the open page of an add-on that the user turned off,
        and in a private page once the user took it out of those."""
        extension = self.add_on(incognito_override='spanning')
        extension.startup()
        private = head.open_private_window(self)
        self.load_url(private, 'http://page.test/page')
        self.wait_ready(private)
        page = self.open_page()
        self.assert_allowed(private)
        self.assert_allowed(page)

        head_contentscript.developer_private(self, 'updateExtensionConfiguration', {
            'extensionId': extension.id, 'incognitoAccess': False})
        wait_for(lambda: self.browser.extension_info(extension.id)['incognitoAccess']['isActive']
                 is False, what='the switch')
        self.assert_gone(private)
        # The add-on has loaded again, and may do the same in normal windows.
        self.assert_allowed(self.open_page())
        self.assert_gone(private)
        head.close_window(self, head.window_of(self, private))

        page = self.open_page()
        self.assert_allowed(page)
        head.set_enabled(self, extension, False)
        self.assert_gone(page)
        extension.unload(check=False)

    def test_not_allowed_in_private_windows(self):
        self.add_on().startup()
        private = head.open_private_window(self)
        self.load_url(private, 'http://page.test/page')
        self.assertFalse(private.eval('document.documentElement.hasAttribute("ready-script")'))
        head.close_window(self, head.window_of(self, private))

    def test_web_request_sees_them(self):
        """Blocking extensions see a content script's requests as before."""
        blocker = self.load_extension(
            manifest={'permissions': ['webRequest', 'webRequestBlocking', '<all_urls>']},
            background=JS('''function background() {
              browser.webRequest.onBeforeRequest.addListener(({url, type, initiator}) => {
                browser.test.sendMessage("request", type);
                return {cancel: url.includes("block")};
              }, {urls: ["http://allowed.test/*"]}, ["blocking"]);
            }'''))
        blocker.startup()
        self.add_on().startup()
        page = self.open_page()
        self.assert_allowed(page)
        self.assertEqual(blocker.await_message('request'), 'xmlhttprequest')
        self.assert_refused(page, 'http://allowed.test/echo?block')
        self.assertEqual(blocker.await_message('request'), 'xmlhttprequest')


class CompromisedRendererRequestsTest(RequestsTest):
    """The page's process can send what a content script can, and no more. The
    test plays a compromised one, as test_compromised_renderer.py does."""

    def test_forged_header(self):
        """A header that tells a server where the request comes from."""
        extension = self.add_on()
        extension.files['content.js'] += '''
          const request = new Request("http://allowed.test/echo", {headers: {"xec-fetch-site": "none"}});
          addEventListener("forge", () => fetch(request));'''
        extension.startup()
        page = self.open_page()
        self.assert_allowed(page)
        self.server.headers.pop('/echo', None)
        logged = self.browser.log_path.stat().st_size
        self.assertTrue([pid for pid in web_renderers(self.browser.proc.pid)
                         if overwrite(pid, b'xec-fetch-site', b'sec-fetch-site')])
        page.eval('dispatchEvent(new Event("forge"))')
        wait_for(lambda: b'Forbidden Sec- header from renderer'
                 in self.browser.log_path.read_bytes()[logged:], what='the refusal')
        self.assertNotIn('/echo', self.server.headers)


class BlockedHostTest(RequestsTest):
    """Chromium's menu that keeps every extension off a site, which this
    browser has off, writes the same list as the policy runtime_blocked_hosts."""

    browser_args = (*RequestsTest.browser_args, '--enable-features=ExtensionsMenuAccessControl')

    def test_blocked_host(self):
        """The user keeps every extension off a site."""
        self.add_on().startup()
        page = self.open_page()
        self.assert_allowed(page)
        settings = self.browser.new_tab('chrome://extensions')
        wait_for(lambda: settings.eval('!!chrome.developerPrivate'), what='chrome://extensions')
        sites = json.dumps({'siteSet': 'USER_RESTRICTED', 'hosts': ['http://allowed.test']})
        settings.eval(f'chrome.developerPrivate.addUserSpecifiedSites({sites})')
        try:
            self.assert_refused(page)
        finally:
            settings.eval(f'chrome.developerPrivate.removeUserSpecifiedSites({sites})')
        self.assert_allowed(page)


class RequestCookiesTest(RequestsTest):
    """The requests have the cookies of the page's own store, as in Firefox:
    SameSite=None's and those without SameSite, though this browser blocks other
    sites' cookies in the page's own requests."""

    def echoed(self, page, **ask):
        return self.ask(page, 'http://allowed.test/echo', **ask)['text']

    def visit(self, page, path):
        """Sets allowed.test's cookies in the page's store, and goes back to
        page.test."""
        self.load_url(page, f'http://allowed.test{path}')
        self.load_url(page, 'http://page.test/page')
        self.wait_ready(page)

    def test_01_cookies(self):
        self.add_on().startup()
        page = self.open_tab('http://page.test/page')
        self.visit(page, '/set-normal')
        for ask in ({}, {'credentials': 'include'}, {'how': 'xhr'}):
            self.assertEqual(self.echoed(page, **ask), 'none=normal; plain=normal', ask)
        self.assertEqual(self.echoed(page, credentials='omit'), '')
        # A redirect to a host without permission sends it none.
        self.load_url(page, 'http://other.test/set-normal')
        self.load_url(page, 'http://page.test/page')
        self.wait_ready(page)
        self.server.headers.pop('/other', None)
        self.assert_refused(page, 'http://allowed.test/to-other', credentials='include')
        self.assertNotIn('Cookie', self.server.headers['/other'])
        # Nor does the page's own request, and the page can't read from the HTTP
        # cache what the content script got.
        page.eval(answers('page'))
        self.ask(page, 'http://allowed.test/echo', name='page', mode='no-cors', credentials='include')
        self.assertNotIn('Cookie', self.server.headers['/echo'])
        url = 'http://allowed.test/cached'
        self.assertEqual(self.ask(page, url)['text'], 'none=normal; plain=normal')
        self.assertEqual(self.ask(page, url, name='page')['text'], '')

    def test_02_other_stores(self):
        """A private window and a container have cookies of their own. The
        normal store has those of test_01."""
        extension = self.add_on(
            permissions=['http://allowed.test/*', 'cookies'],
            incognito_override='spanning',
            background=JS('''function background() {
              browser.test.onMessage.addListener(async url => {
                await browser.tabs.create({url, cookieStoreId: "firefox-container-1"});
                browser.test.sendMessage("opened");
              });
            }'''))
        extension.startup()

        known = {target['id'] for target in self.browser.targets()}
        extension.send_message('http://page.test/page')
        extension.await_message('opened')
        contained = Page(wait_for(lambda: next(
            (target for target in self.browser.targets()
             if target['id'] not in known and target['url'] == 'http://page.test/page'), None),
            what='the tab in the container'))
        self.wait_ready(contained)
        self.assertEqual(self.echoed(contained), '')
        self.visit(contained, '/set-container')
        self.assertEqual(self.echoed(contained), 'none=container; plain=container')

        private = head.open_private_window(self)
        self.load_url(private, 'http://page.test/page')
        self.wait_ready(private)
        self.assertEqual(self.echoed(private), '')
        self.visit(private, '/set-private')
        self.assertEqual(self.echoed(private), 'none=private; plain=private')
        self.assertEqual(self.echoed(private, how='xhr'), 'none=private; plain=private')

        self.assertEqual(self.echoed(contained), 'none=container; plain=container')
        self.assertEqual(self.echoed(self.open_page()), 'none=normal; plain=normal')
        head.close_window(self, head.window_of(self, private))

    def test_03_own_site_in_another_sites_frame(self):
        """There a script has all the cookies of its frame's own site, as in
        Firefox, unless another site redirects to it. The frame's page has none."""
        self.add_on(permissions=['http://allowed.test/*', 'http://page.test/*']).startup()
        page = self.open_tab('http://page.test/set-normal')
        self.load_url(page, 'http://other.test/frame')
        frame = self.browser.page('page.test/page')
        self.addCleanup(frame.close)
        self.wait_ready(frame)
        self.assertEqual(self.ask(frame, 'http://page.test/echo')['text'],
                         'none=normal; plain=normal; lax=normal; strict=normal')
        self.assertEqual(self.ask(frame, 'http://allowed.test/to-page')['text'],
                         'none=normal; plain=normal')
        self.assertEqual(frame.eval('fetch("/echo").then(response => response.text())'), '')
        self.assertEqual(self.ask(frame, 'http://page.test/cached')['text'],
                         'none=normal; plain=normal; lax=normal; strict=normal')
        self.assertEqual(frame.eval('fetch("/cached", {cache: "force-cache"}).then(response => response.text())'), '')


if __name__ == '__main__':
    unittest.main()
