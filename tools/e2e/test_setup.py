"""oganesson's setup, chrome://settings/setup
(oganesson/settings/setup-page.patch, src/.../setup_page/setup_page.ts).

Until setup is finished, every browser traffic row is held: a fresh profile
reaches nothing but the page the user opens (HeldTest, from the browser's
NetLog). It finishes in one of three ways: Use defaults, Paranoid mode, or
Keep these choices and finish (or Next to Done). A first run opens it with
every step; later starts open it with only the new choices until it is
finished, and never after.

These tests run without --no-first-run, which skips setup.
"""

import json
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from harness import BrowserTest, Server, wait_for
from test_firefox_sync import FIND

STEP = ("document.querySelector('settings-ui')?.shadowRoot?"
        ".querySelector('settings-setup-page')")
TRAFFIC = f"{STEP}.shadowRoot.querySelector('#traffic')"
OPT_INS = f"{STEP}.shadowRoot.querySelector('settings-privacy-opt-ins')"
HARDENING = f"{STEP}.shadowRoot.querySelector('settings-hardening')"
GET_PREF = "chrome.settingsPrivate.getPref('{}').then(p => p.value)"
LOCAL = {'127.0.0.1', 'localhost'}
PAGE = (200, {'Content-Type': 'text/html'}, b'<!doctype html><title>page</title>')


class SetupPageTest(BrowserTest):
    first_run = True

    def setup_page(self, url='chrome://settings/setup'):
        page = self.browser.page(url, timeout=30)
        wait_for(lambda: page.eval(f"!!{STEP}?.steps_?.length"), what='the setup page')
        return page

    def steps(self, page):
        return page.eval(f"{STEP}.steps_.map(step => step.id)")

    def click(self, page, button):
        page.eval(f"{STEP}.shadowRoot.querySelector('#{button}').click()")

    def hidden(self, page, button):
        return page.eval(f"{STEP}.shadowRoot.querySelector('#{button}').hidden")

    def wait_step(self, page, step):
        wait_for(lambda: page.eval(f"{STEP}.step_") == step, what=f'the {step} step')

    def wait_finished(self, page):
        wait_for(lambda: page.eval(f"{TRAFFIC}.state_.setupFinished") is True,
                 what='setup finished')


class OfflineSetupTest(SetupPageTest):
    """Every address the browser asks for goes nowhere, but the page's: the
    NetLog still lists each request and lookup."""

    @classmethod
    def setUpClass(cls):
        cls.site = Server({'/page.html': PAGE})
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-held-'))
        # The NetLog starts again at each start.
        cls.netlog = cls.folder / 'netlog.json'
        cls.browser_args = (
            '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
            '--component-updater=fast-update', f'--log-net-log={cls.netlog}')
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.site.stop()
        shutil.rmtree(cls.folder, ignore_errors=True)

    def hosts(self):
        """Every host the browser requested or looked up since it started."""
        text = self.netlog.read_text(errors='replace') if self.netlog.exists() else ''
        events = text.split('"events"', 1)[-1] if '"events"' in text else ''
        hosts = {urlsplit(url).hostname for url in
                 re.findall(r'"url":"((?:https?|wss?)://[^"]+)"', events)}
        for host in re.findall(r'"host":"([^"]+)"', events):
            hosts.add(urlsplit(host).hostname if '://' in host else host.rsplit(':', 1)[0])
        return hosts - {None}


class HeldTest(OfflineSetupTest):

    def test_nothing_but_the_page_before_setup(self):
        # The first start: certificate checks come within seconds with
        # fast-update, extension and filter list updates soon after.
        page = self.setup_page()
        wait_for(lambda: page.eval(f"{TRAFFIC}?.state_?.setupFinished") is False,
                 what='the browser traffic state')
        self.browser.new_tab(self.site.url('/page.html'))
        time.sleep(60)
        self.browser.quit()
        hosts = self.hosts()
        print(f'\n  before setup: {sorted(hosts)}')
        self.assertTrue(hosts, 'the NetLog lists the page')
        self.assertLessEqual(hosts, LOCAL)
        self.browser.start()


class UseDefaultsTest(OfflineSetupTest):

    def test_direct_after_use_defaults(self):
        # A later start: setup again, with only the new choices.
        self.setup_page()
        self.browser.quit()
        self.browser.start()
        page = self.setup_page('chrome://settings/setup?existing')
        self.click(page, 'useDefaults')
        self.wait_step(page, 'done')
        self.wait_finished(page)
        self.assertEqual(page.eval(f"{TRAFFIC}.state_.preset"), 'direct')
        # Direct as before setup existed: the certificate data at Google's.
        wait_for(lambda: 'update.googleapis.com' in self.hosts(), timeout=120,
                 what="the certificate components' check")
        time.sleep(30)
        self.browser.quit()
        print(f'\n  after Use defaults: {sorted(self.hosts())}')
        self.browser.start()


class StepsTest(SetupPageTest):

    def set_sync_server(self, page):
        """Sync's step has Settings' account server field, to sign in with."""
        field = (f"{STEP}.shadowRoot.querySelector('settings-firefox-sync-servers')"
                 "?.shadowRoot?.querySelector('#firefoxSyncServer')")
        wait_for(lambda: page.eval(f"!!{field}"), what='the account server field')
        page.eval(f"(f => {{ f.value = 'sync.example.com';"
                  f" f.dispatchEvent(new Event('change')); }})({field})")
        server = ("import('chrome://resources/js/cr.js').then(cr =>"
                  " cr.sendWithPromise('getFirefoxSyncStatus')).then(s => s.server)")
        wait_for(lambda: page.eval(server) == 'https://sync.example.com', what='the server')

    def test_1_first_run_shows_every_step(self):
        page = self.setup_page()
        self.assertEqual(self.steps(page), [
            'welcome', 'import', 'sync', 'traffic', 'google', 'search', 'tabs', 'passwords',
            'privacy', 'hardening', 'default', 'done'])
        # Welcome: Use defaults, Paranoid mode, or Next.
        self.assertTrue(self.hidden(page, 'skip'))
        self.assertTrue(self.hidden(page, 'keep'))
        self.assertTrue(page.eval(f"!!{STEP}.shadowRoot.querySelector('#useDefaults')"))
        self.assertTrue(page.eval(f"!!{STEP}.shadowRoot.querySelector('#paranoid')"))
        self.click(page, 'next')
        # Import and Sync can be skipped; Browser traffic can't. Every step
        # after Welcome can finish setup.
        for step in ('import', 'sync'):
            self.wait_step(page, step)
            wait_for(lambda: not self.hidden(page, 'skip'), what='Skip')
            self.assertFalse(self.hidden(page, 'keep'))
            if step == 'sync':
                self.set_sync_server(page)
            self.click(page, 'skip')
        self.wait_step(page, 'traffic')
        self.assertTrue(self.hidden(page, 'skip'))
        self.assertFalse(self.hidden(page, 'keep'))
        # Through my server needs a server that answered: Next waits, and so
        # does Keep these choices and finish.
        page.eval("chrome.send('applyBrowserTrafficPreset', ['throughServer'])")
        wait_for(lambda: page.eval(f"{STEP}.shadowRoot.querySelector('#next').disabled"),
                 what='Next disabled without a server')
        self.assertTrue(page.eval(f"{STEP}.shadowRoot.querySelector('#keep').disabled"))
        # Shut in: uBO's lists have an Update now of their own. Shut in keeps
        # the routes, and with no server a row through it is idle: from Direct.
        update = (f"{TRAFFIC}.shadowRoot.querySelector('#row_content_blocker')"
                  ".querySelector('.update-now')")
        page.eval("chrome.send('applyBrowserTrafficPreset', ['direct'])")
        page.eval("chrome.send('applyBrowserTrafficPreset', ['shutIn'])")
        wait_for(lambda: page.eval(f"{update}.offsetParent !== null"),
                 what="Update now on uBO's row under Shut in")
        # The rows of Chrome Web Store extensions and of Firefox add-ons.
        for row in ('extensions', 'firefox_extensions'):
            self.assertEqual(page.eval(
                f"{TRAFFIC}.shadowRoot.querySelector('#row_{row} .download').value"),
                'onRequest')
        page.eval("chrome.send('applyBrowserTrafficPreset', ['direct'])")
        wait_for(lambda: not page.eval(f"{STEP}.shadowRoot.querySelector('#next').disabled"),
                 what='Next enabled for Direct')
        wait_for(lambda: page.eval(f"{update}.offsetParent === null"),
                 what="no Update now on uBO's row under Direct")
        self.click(page, 'next')
        self.wait_step(page, 'google')
        # Every Google opt-in starts off; turning one on here turns it on in
        # Settings.
        toggle = f"{STEP}.shadowRoot.querySelector('#{{}}')"
        wait_for(lambda: page.eval(f"!!{toggle.format('googleLens')}"), what='the switches')
        for name in ('googleLens', 'translatePages', 'googleCast', 'pushMessages'):
            self.assertIs(page.eval(f"{toggle.format(name)}.checked"), False)
        self.assertTrue(page.eval(f"{toggle.format('translateEngine')}.hidden"))
        page.eval(f"{toggle.format('googleLens')}.click()")
        page.eval(f"{toggle.format('translatePages')}.click()")
        wait_for(lambda: not page.eval(f"{toggle.format('translateEngine')}.hidden"),
                 what='the translation engines')
        page.eval(f"{toggle.format('translateEngine')}.querySelectorAll('.card')[1].click()")
        wait_for(lambda: page.eval(GET_PREF.format('oganesson.translate.engine')) == 'google',
                 what='the engine pref')
        # Casting on, then off again: on, a later start of this profile could
        # look for devices while test_cast listens.
        for on in (True, False):
            page.eval(f"{toggle.format('googleCast')}.click()")
            wait_for(lambda: page.eval(GET_PREF.format('oganesson.google.cast_enabled')) is on,
                     what='the casting pref')
        page.eval(f"{toggle.format('pushMessages')}.click()")
        wait_for(lambda: page.eval(GET_PREF.format('helium.services.web_push')) is True,
                 what='the push messages pref')
        self.click(page, 'next')
        self.wait_step(page, 'search')

        settings = self.browser.new_tab('chrome://settings/search')
        lens = (f"({FIND})('settings-search-page')?.shadowRoot"
                "?.querySelector('#googleLens')")
        wait_for(lambda: settings.eval(f'!!{lens}'), what='the Lens switch')
        wait_for(lambda: settings.eval(f'{lens}.checked') is True, what='Lens on in Settings')
        self.browser.close_target(settings)
        settings = self.browser.new_tab('chrome://settings/languages')
        translate = f"({FIND})('settings-translate-page')?.shadowRoot"
        wait_for(lambda: settings.eval(f'!!{translate}?.querySelector("#translatePages")'),
                 what='the translation switch')
        wait_for(lambda: settings.eval(
            f'{translate}.querySelector("#translatePages").checked') is True,
            what='translation on in Settings')
        wait_for(lambda: settings.eval(
            f'{translate}.querySelector("controlled-radio-button[name=google]").checked') is True,
            what='Google Translate picked in Settings')
        self.browser.close_target(settings)
        settings = self.browser.new_tab('chrome://settings/updates')
        push = (f"({FIND})('settings-push-messages')?.shadowRoot"
                "?.querySelector('#pushMessages')")
        wait_for(lambda: settings.eval(f'!!{push}'), what='the push switch')
        wait_for(lambda: settings.eval(f'{push}.checked') is True,
                 what='push messages on in Settings')
        # Until setup is finished, Browser traffic says nothing downloads.
        held = (f"({FIND})('settings-browser-traffic')?.shadowRoot"
                "?.querySelector('#held')")
        wait_for(lambda: settings.eval(f'!!{held}'), what='the held notice')
        self.browser.close_target(settings)

        # Keep these choices and finish, from Search.
        self.assertIs(page.eval(f"{TRAFFIC}.state_.setupFinished"), False)
        self.click(page, 'keep')
        self.wait_step(page, 'done')
        self.wait_finished(page)
        self.assertTrue(self.hidden(page, 'back'))
        self.assertEqual(page.eval(f"{TRAFFIC}.state_.preset"), 'direct')

    def test_2_later_starts_show_only_the_new_choices(self):
        self.browser.quit()
        path = self.browser.profile / 'Local State'
        state = json.loads(path.read_text())
        self.assertTrue(state['browser_traffic']['setup_finished'])
        state['browser_traffic']['setup_finished'] = False
        path.write_text(json.dumps(state))
        self.browser.start()
        page = self.setup_page('chrome://settings/setup?existing')
        self.assertEqual(self.steps(page),
                         ['welcome', 'traffic', 'privacy', 'hardening', 'done'])
        self.click(page, 'next')
        self.wait_step(page, 'traffic')
        self.click(page, 'next')
        self.wait_step(page, 'privacy')
        # The defaults: third-party cookies blocked, Helium's default; the
        # local address shown to WebRTC, Chromium's.
        toggles = wait_for(lambda: page.eval(
            f"{OPT_INS}?.shadowRoot && [...{OPT_INS}.shadowRoot.querySelectorAll("
            "'settings-toggle-button, cr-toggle')].map(t => t.checked)"),
            what='the privacy opt-ins')
        self.assertEqual(toggles, [True, False, False, False])
        self.click(page, 'next')
        self.wait_step(page, 'hardening')
        # dubna's hardening opt-ins, all off (test_hardening has what they do).
        wait_for(lambda: page.eval(f"{HARDENING}?.items_?.length"), what='the hardening items')
        self.assertEqual(page.eval(f"{HARDENING}.items_.map(item => item.on)"), [False] * 5)
        self.click(page, 'next')
        self.wait_step(page, 'done')
        self.wait_finished(page)

    def test_3_finished_starts_open_no_setup(self):
        self.browser.quit()
        self.browser.start()
        self.assertFalse(any('settings/setup' in t['url'] for t in self.browser.targets()))


class ParanoidTest(SetupPageTest):

    @classmethod
    def setUpClass(cls):
        cls.site = Server({'/page.html': PAGE})
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.site.stop()

    def test_1_paranoid_mode(self):
        page = self.setup_page()
        self.click(page, 'paranoid')
        self.wait_step(page, 'done')
        self.wait_finished(page)
        self.assertEqual(page.eval(f"{TRAFFIC}.state_.preset"), 'shutIn')
        for pref, value in (('profile.cookie_controls_mode', 1),
                            ('webrtc.ip_handling_policy', 'default_public_interface_only'),
                            ('enable_do_not_track', True),
                            ('oganesson.outside_links_in_incognito', True),
                            ('helium.noise.enabled', True)):
            wait_for(lambda: page.eval(GET_PREF.format(pref)) == value, what=pref)
        wait_for(lambda: not self.hidden(page, 'restart'), what='Restart now on Done')
        # The Privacy page has the same switches, and every hardening one on.
        settings = self.browser.new_tab('chrome://settings/privacy')
        opt_ins = f"({FIND})('settings-privacy-opt-ins')?.shadowRoot"
        wait_for(lambda: settings.eval(
            f"{opt_ins} && [...{opt_ins}.querySelectorAll('settings-toggle-button, cr-toggle')]"
            ".every(t => t.checked)"), what='every opt-in on in Settings')
        hardening = f"({FIND})('settings-hardening')"
        wait_for(lambda: settings.eval(f"{hardening}?.items_?.length"), what='the hardening items')
        self.assertEqual(settings.eval(f"{hardening}.items_.map(item => item.on)"), [True] * 5)
        self.browser.close_target(settings)

    def test_2_outside_links_open_in_incognito(self):
        # Another app opens a link: a second process passes it on.
        regular = next(t for t in self.browser.targets() if t['type'] == 'page')
        url = self.site.url('/page.html')
        subprocess.run([str(self.browser.binary), f'--user-data-dir={self.browser.profile}',
                        f'--ozone-platform={"wayland" if self.browser.labwc else "x11"}', url],
                       env=self.browser.env(), timeout=60, check=True)
        tab = self.browser.page('/page.html')
        contexts = {info['targetId']: info['browserContextId'] for info in
                    self.browser.browser_call('Target.getTargets')['targetInfos']}
        self.assertNotEqual(contexts[tab.id], contexts[regular['id']])

    def test_3_use_defaults_turns_hardening_off(self):
        # Setup again after Paranoid mode, which turned every hardening one on.
        self.browser.new_tab('chrome://settings/setup?existing')
        page = self.setup_page('chrome://settings/setup?existing')
        self.click(page, 'useDefaults')
        self.wait_step(page, 'done')
        # All off: the settings in use, so none waits for a restart.
        settings = self.browser.new_tab('chrome://settings/privacy')
        hardening = f"({FIND})('settings-hardening')"
        wait_for(lambda: settings.eval(f"{hardening}?.items_?.length"), what='the hardening items')
        self.assertEqual(settings.eval(f"{hardening}.items_.map(item => [item.on, item.restart])"),
                         [[False, False]] * 5)
        self.browser.close_target(settings)


if __name__ == '__main__':
    unittest.main()
