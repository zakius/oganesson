"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_captivePortal.js.

The add-on's code is Firefox's, as it is. Firefox checks at its start, when the
network changes and on cps.recheckCaptivePortal(). This browser makes no check
for the API: it checks when a page fails to load, and only with a server that
the user has set (head_captivePortal.py). So the port's recheck is a page with a
bad certificate. An empty answer (204) is Firefox's success page.
canonicalURL is the server's /connectivitycheck, and changes too when the
recheck turns the detection off and on.

terminateBackground() is the event page stopping when idle, quick with
EVENT_PAGE_ARGS. Left out: assertPersistentListeners(), which reads Gecko's
primed listeners; that the page runs again for the next event stays checked.

The state goes back to "unknown" when the computer's network changes, which any
container that starts or stops does, so that state can come between those of the
checks: await_state() skips it."""

import contextlib
import shutil
import tempfile
from pathlib import Path

from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest
from firefox.head_captivePortal import set_server
from firefox.head_containers import set_pref
from harness import Server
from test_browser_traffic import certificate

SUCCESS = (204, {}, b'')
OTHER = (200, {'Content-Type': 'text/html'}, b'<!doctype html><title>Sign in</title>')


class CaptivePortalTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)
    prefs = {'helium': {'services': {'schema_version': 2}}}
    local_state = {'browser_traffic': {'server': 'https://portal.test/'}}
    hosts = ('portal.test',)
    response = SUCCESS

    @classmethod
    def setUpClass(cls):
        cls.routes = {'/connectivitycheck': lambda headers: cls.response}
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-captive-portal-'))
        # A page of a host whose certificate the browser doesn't trust.
        cls.broken = Server({}, tls=certificate(cls.folder, 'example.com'))
        cls.host_rules = (f'MAP example.com 127.0.0.1:{cls.broken.port}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.broken.stop()
        shutil.rmtree(cls.folder)

    @contextlib.contextmanager
    def recheck(self, response):
        """cps.recheckCaptivePortal(), answered with `response`. The browser
        waits up to 10 minutes between two checks with the same result; turning
        the detection off and on makes the next one start at once."""
        type(self).response = response
        for on in (False, True):
            set_pref(self, 'helium.services.connectivity_check', on)
        page = self.browser.new_tab('https://example.com/')
        try:
            yield
        finally:
            self.browser.close_target(page)

    def await_state(self, extension):
        """The state of the next check."""
        state = 'unknown'
        while state == 'unknown':
            state = extension.await_message('state')['state']
        return state

    def test_01_captivePortal_basic(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'permissions': ['captivePortal'],
                'background': {'persistent': False},
            },
            background=JS('''async function background() {
      browser.captivePortal.onConnectivityAvailable.addListener(details => {
        browser.test.log(
          `onConnectivityAvailable received ${JSON.stringify(details)}`
        );
        browser.test.sendMessage("connectivity", details);
      });

      browser.captivePortal.onStateChanged.addListener(details => {
        browser.test.log(`onStateChanged received ${JSON.stringify(details)}`);
        browser.test.sendMessage("state", details);
      });

      browser.captivePortal.canonicalURL.onChange.addListener(details => {
        browser.test.sendMessage("url", details);
      });

      browser.test.onMessage.addListener(async msg => {
        if (msg == "getstate") {
          browser.test.sendMessage(
            "getstate",
            await browser.captivePortal.getState()
          );
        }
      });
    }'''))
        extension.startup()

        extension.send_message('getstate')
        details = extension.await_message('getstate')
        self.assertEqual(details, 'unknown', 'initial state')

        # Again if the network changes between the check and getState().
        for _ in range(3):
            with self.recheck(SUCCESS):
                details = extension.await_message('connectivity')
                self.assertEqual(details['status'], 'clear', 'initial connectivity')
                self.assertEqual(self.await_state(extension), 'not_captive',
                                 'state after initial check')
            extension.send_message('getstate')
            details = extension.await_message('getstate')
            if details != 'unknown':
                break
        self.assertEqual(details, 'not_captive', 'initial state')

        # REFRESH to other
        with self.recheck(OTHER):
            self.assertEqual(self.await_state(extension), 'locked_portal', 'state in portal')

        # REFRESH to success
        with self.recheck(SUCCESS):
            details = extension.await_message('connectivity')
            self.assertEqual(details['status'], 'captive', 'final connectivity')
            self.assertEqual(self.await_state(extension), 'unlocked_portal',
                             'state after unlocking portal')

        # Test event page terminate/waken
        extension.terminate_background()

        # REFRESH 2nd pass to other
        with self.recheck(OTHER):
            self.assertEqual(self.await_state(extension), 'locked_portal', 'state in portal')

        # Test event page terminate/waken with settings
        extension.terminate_background()

        set_server(self, 'https://example.com')
        # After those of the rechecks.
        url = extension.await_message('url')
        while url['value'] in ('', 'http://portal.test/connectivitycheck'):
            url = extension.await_message('url')
        self.assertEqual(url['value'], 'http://example.com/connectivitycheck',
                         'The canonicalURL setting has the expected value.')

        # A page that the browser reloads after the sign-in may check once more.
        extension.unload(check=False)
