"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_auth.js.

The add-ons' code is Firefox's, as it is. The server answers a login with a
page that names an empty icon, so that the tab requests no favicon, which the
add-ons would see. Each realm is a random one, so the browser's cache of logins
needs no clearing (Firefox's net:clear-active-logins). What differs:
- Chromium sends one onBeforeRequest for a request that logs in; Firefox sends
  another after the login.
- An add-on that answers onAuthRequired with {cancel: true} cancels the login
  here, and the page shows the server's 401 answer: onCompleted, where Firefox
  has onErrorOccurred.
- When several add-ons have a login, Chromium takes the one of the add-on
  installed last, Firefox the first listener's.

Left out:
- test_webRequest_auth_proxy: its server asks for a proxy's login although the
  browser uses no proxy, which Chromium refuses
  (ERR_UNEXPECTED_PROXY_AUTH). test_ext_proxy_onauthrequired.py has a real
  proxy.
- In test_asyncBlocking_onAuthRequired_startup_primed, that the background
  starts only when the request comes: this browser starts it with the
  browser."""

import base64
import json
import random
import urllib.parse

from extension_test_utils import JS, FirefoxTest
from firefox.head_dnr import serve_every_method

BASE_URL = 'http://example.com'
# Save seen realms for cache checking.
REALMS = set()
CREDENTIALS = {'authCredentials': {'username': 'testuser', 'password': 'testpass'}}
BACKGROUND = r'''function background(config) {
    let path = config.path;
    browser.webRequest.onBeforeRequest.addListener(
      details => {
        browser.test.log(
          `onBeforeRequest called with ${details.requestId} ${details.url}`
        );
        browser.test.sendMessage("onBeforeRequest");
        return (
          config.onBeforeRequest.hasOwnProperty("result") &&
          config.onBeforeRequest.result
        );
      },
      { urls: [path] },
      config.onBeforeRequest.hasOwnProperty("extra")
        ? config.onBeforeRequest.extra
        : []
    );
    browser.webRequest.onAuthRequired.addListener(
      (details, asyncBlockingCb) => {
        browser.test.log(
          `onAuthRequired called with ${details.requestId} ${details.url}`
        );
        browser.test.assertEq(
          config.realm,
          details.realm,
          "providing www authorization"
        );

        if (config.asyncBlocking) {
          browser.test.assertEq(
            "function",
            typeof asyncBlockingCb,
            "expect onAuthRequired to receive a callback parameter with asyncBlocking extra"
          );
          // Delay the asyncBlockingCb call.
          // eslint-disable-next-line mozilla/no-arbitrary-setTimeout
          setTimeout(() => {
            browser.test.sendMessage("onAuthRequired");
            asyncBlockingCb(
              config.onAuthRequired.hasOwnProperty("result")
                ? config.onAuthRequired.result
                : null
            );
          }, 100);
          // NOTE: Return values from an asyncBlocking listeners are expected to be ignored.
          // If this return value isn't ignored then the test case is expected to get stuck
          // and fail with a timeout, and test logs to show that the request was cancelled.
          return { cancel: true };
        }

        browser.test.assertEq(
          undefined,
          asyncBlockingCb,
          "expect no onAuthRequired callback parameter without asyncBlocking extra"
        );
        browser.test.sendMessage("onAuthRequired");
        return (
          config.onAuthRequired.hasOwnProperty("result") &&
          config.onAuthRequired.result
        );
      },
      { urls: [path] },
      config.onAuthRequired.hasOwnProperty("extra")
        ? config.onAuthRequired.extra
        : []
    );
    browser.webRequest.onCompleted.addListener(
      details => {
        browser.test.log(
          `onCompleted called with ${details.requestId} ${details.url}`
        );
        browser.test.sendMessage("onCompleted");
      },
      { urls: [path] }
    );
    browser.webRequest.onErrorOccurred.addListener(
      details => {
        browser.test.log(
          `onErrorOccurred called with ${JSON.stringify(details)}`
        );
        browser.test.sendMessage("onErrorOccurred");
      },
      { urls: [path] }
    );
  }'''


def authenticate(headers):
    query = {name: values[0] for name, values in urllib.parse.parse_qs(
        urllib.parse.urlparse(headers['Path']).query).items()}
    realm = query.get('realm', 'mochitest')
    login = headers.get('Authorization', '').removeprefix('Basic ')
    expected = f'{query["user"]}:{query["pass"]}' if 'user' in query else None
    if realm in REALMS and login and expected in (None, base64.b64decode(login).decode()):
        return (200, {'Content-Type': 'text/html'},
                b'<!DOCTYPE html><link rel="icon" href="data:,">ok, got authorization')
    REALMS.add(realm)
    return (401, {'Content-Type': 'text/html', 'WWW-Authenticate': f'basic realm="{realm}"'},
            b'<!DOCTYPE html><link rel="icon" href="data:,">auth required')


def new_realm():
    return f'webRequest_auth{random.random()}'


class WebRequestAuthTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/authenticate.sjs': authenticate}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        serve_every_method(cls.server)

    def get_extension(self, config, permissions=('webRequestBlocking',)):
        extension = self.load_extension(
            manifest={
                'permissions': [config['path'], 'webRequest', *permissions],
            },
            background=JS(BACKGROUND, json.dumps(config)))
        extension.startup()
        return extension

    def load(self, realm, extensions, messages, query=''):
        """A tab goes to a page that needs a login for `realm`. Each add-on
        sends `messages`."""
        content_page = self.open_tab(f'{BASE_URL}/authenticate.sjs?realm={realm}{query}')
        for extension in extensions:
            for message in messages:
                extension.await_message(message)
        return content_page

    def check_auth(self, permissions, async_blocking=False):
        realm = new_realm()
        extension = self.get_extension({
            'asyncBlocking': async_blocking,
            'path': f'{BASE_URL}/*',
            'realm': realm,
            'onBeforeRequest': {
                'extra': ['blocking'] if 'webRequestBlocking' in permissions else [],
            },
            'onAuthRequired': {
                'extra': ['asyncBlocking'] if async_blocking else ['blocking'],
                'result': CREDENTIALS,
            },
        }, permissions)

        content_page = self.load(realm, [extension],
                                 ['onBeforeRequest', 'onAuthRequired', 'onCompleted'])
        self.assertIn('ok, got authorization', content_page.eval('document.body.textContent'))
        self.browser.close_target(content_page)

        # Second time around to test cached credentials
        content_page = self.load(realm, [extension], ['onBeforeRequest', 'onCompleted'])
        self.browser.close_target(content_page)
        extension.unload()

    def test_01_webRequest_auth_with_webRequestBlocking(self):
        self.check_auth(['webRequestBlocking'])

    def test_02_webRequest_auth_with_webRequestAuthProvider(self):
        self.check_auth(['webRequestAuthProvider'])

    def test_03_webRequest_auth_with_asyncBlocking(self):
        # Test asyncBlocking with webRequestBlocking permission
        self.check_auth(['webRequestBlocking'], async_blocking=True)
        # Test asyncBlocking with webRequestAuthProvider permission
        self.check_auth(['webRequestAuthProvider'], async_blocking=True)

    def test_04_mutually_exclusive_asyncBlocking_and_blocking(self):
        extension = self.load_extension(
            manifest={
                'permissions': [
                    'webRequest',
                    'webRequestAuthProvider',
                    'https://example.org/*',
                ],
            },
            background=JS(r'''function background() {
      try {
        browser.webRequest.onAuthRequired.addListener(
          () => {},
          { urls: ["https://example.org/*"] },
          ["blocking", "asyncBlocking"]
        );
        browser.test.fail(
          "onAuthRequired.addListener should have raised an exception"
        );
        browser.test.notifyFail("add-listener-error");
      } catch (err) {
        browser.test.assertEq(
          "'blocking' and 'asyncBlocking' are mutually exclusive",
          err.message,
          "Got the expected error when blocking and asyncBlocking are requested for the same listener"
        );
        browser.test.notifyPass("add-listener-error");
      }
    }'''))
        extension.startup()
        extension.await_finish('add-listener-error')
        extension.unload()

    def config(self, realm, result=None, extra=('blocking',)):
        on_auth_required = {'extra': extra}
        if result is not None:
            on_auth_required['result'] = result
        return {
            'path': f'{BASE_URL}/*',
            'realm': realm,
            'onBeforeRequest': {'extra': extra},
            'onAuthRequired': on_auth_required,
        }

    def check_cancelled(self, first_result):
        realm = new_realm()
        extensions = [self.get_extension(self.config(realm, first_result)),
                      self.get_extension(self.config(realm, {'cancel': True}))]
        content_page = self.load(realm, extensions,
                                 ['onBeforeRequest', 'onAuthRequired', 'onCompleted'])
        self.assertIn('auth required', content_page.eval('document.body.textContent'))
        self.browser.close_target(content_page)
        for extension in extensions:
            extension.unload()

    def test_05_webRequest_auth_cancelled(self):
        # Test that any auth listener can cancel.
        self.check_cancelled(CREDENTIALS)

    def test_06_webRequest_auth_nonblocking(self):
        realm = new_realm()
        extensions = [
            self.get_extension(self.config(realm, CREDENTIALS)),
            # non-blocking ext tries to cancel but cannot.
            self.get_extension(self.config(realm, {'cancel': True}, extra=())),
        ]
        content_page = self.load(realm, extensions,
                                 ['onBeforeRequest', 'onAuthRequired', 'onCompleted'])
        self.assertIn('ok, got authorization', content_page.eval('document.body.textContent'))
        self.browser.close_target(content_page)
        for extension in extensions:
            extension.unload()

    def test_07_webRequest_auth_blocking_noreturn(self):
        # The first listener is blocking but doesn't return anything.  The
        # second listener cancels the request.
        self.check_cancelled(None)

    def test_08_webRequest_duelingAuth(self):
        realm = new_realm()
        logins = [{'username': f'testuser_da{n}{random.random()}',
                   'password': f'testpass_da{n}{random.random()}'} for n in (1, 2)]
        extensions = [self.get_extension(self.config(realm, result)) for result in (
            None, {'authCredentials': logins[0]}, {}, {'authCredentials': logins[1]})]

        content_page = self.load(
            realm, extensions, ['onBeforeRequest', 'onAuthRequired', 'onCompleted'],
            query=f'&user={logins[1]["username"]}&pass={logins[1]["password"]}')
        self.assertIn('ok, got authorization', content_page.eval('document.body.textContent'))
        self.browser.close_target(content_page)
        for extension in extensions:
            extension.unload()

    def test_09_asyncBlocking_onAuthRequired_startup(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'background': {'persistent': True},
                'permissions': [
                    'webRequest',
                    'webRequestAuthProvider',
                    'http://example.com/*',
                ],
            },
            background=JS(r'''function background() {
    browser.webRequest.onAuthRequired.addListener(
      (detais, asyncBlockingCb) => {
        asyncBlockingCb({ cancel: true });
        browser.test.sendMessage("onAuthRequired");
      },
      { urls: ["http://example.com/*"] },
      ["asyncBlocking"]
    );
    browser.test.sendMessage("listener-added");
  }'''))
        extension.startup()
        extension.await_message('listener-added')

        self.restart_browser()
        extension.await_message('listener-added')

        content_page = self.open_tab(f'{BASE_URL}/authenticate.sjs?realm={new_realm()}')
        extension.await_message('onAuthRequired')
        self.browser.close_target(content_page)
        extension.unload()
