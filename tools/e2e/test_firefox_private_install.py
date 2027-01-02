"""A click on a .xpi link in a private window (dubna#558)."""
import contextlib
import json
import sqlite3
import time
import unittest

from firefox import head
from harness import (DEVELOPER_MODE, BrowserTest, Page, Server, amo_signed, signature_root_arg,
                     wait_for, zipped)
from test_firefox_add_ons import gecko_extension_id

XPI = {'Content-Type': 'application/x-xpinstall'}
GECKO_ID = 'private-install@oganesson.test'


def add_on(gecko_id):
    manifest = {'manifest_version': 2, 'name': 'Private install test', 'version': '1',
                'background': {'scripts': ['background.js']}}
    if gecko_id:
        manifest['browser_specific_settings'] = {'gecko': {'id': gecko_id}}
    return {'manifest.json': json.dumps(manifest), 'background.js': 'self.started = true;'}


class FirefoxPrivateInstallTest(BrowserTest):
    """As in Firefox, the click opens the install prompt in the private
    window, and the add-on installs for the normal profile, without access to
    private windows. Neither the .xpi nor its address stays. Cancelled, or
    with the private window closed, nothing installs."""

    prefs = DEVELOPER_MODE

    @classmethod
    def setUpClass(cls):
        cls.browser_args = (signature_root_arg(),)
        cls.server = Server({
            '/': (200, {'Content-Type': 'text/html'}, b'<p>add-ons</p>'),
            '/add-on.xpi': (200, XPI, zipped(amo_signed(add_on(GECKO_ID), GECKO_ID))),
            '/no-id.xpi': (200, XPI, zipped(add_on(None))),
        })
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()

    def click(self, path, gesture=True):
        """Opens a private window and downloads `path` there, as a click on a
        link to it does. Returns its tab."""
        page = head.open_private_window(self)
        url = self.server.url('/')
        page.call('Page.navigate', url=url)
        wait_for(lambda: page.eval('location.href + document.readyState', gesture=False)
                 == url + 'complete', what='the page')
        page.eval(f"location.href = '{path}'", gesture=gesture)
        return page

    def files(self):
        return [file.name for file in (self.browser.home / 'Downloads').iterdir()]

    def wait_prompt(self):
        self.browser.wait_view(
            'MdTextButton', match=lambda v: v['Enabled'] == 'true' and v['Text'] == 'Add extension')

    def installed(self):
        page = self.browser.new_tab('chrome://extensions')
        try:
            wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
            infos = page.eval("""new Promise(done => chrome.developerPrivate.getExtensionsInfo(
                {includeDisabled: true}, all => done(all.map(
                    e => ({id: e.id, state: e.state, location: e.location,
                           isPrivate: e.incognitoAccess.isActive})))))""")
        finally:
            self.browser.close_target(page)
        return [info for info in infos if info['id'] == gecko_extension_id(GECKO_ID)]

    def leftovers(self):
        """What is left of an add-on that unzipped and didn't install."""
        return [str(file) for file in self.browser.profile.rglob('background.js')
                if gecko_extension_id(GECKO_ID) not in str(file)
                and file.read_text(errors='replace') == add_on(None)['background.js']]

    def test_cancelled(self):
        page = self.click('/add-on.xpi')
        self.wait_prompt()
        self.assertEqual(self.files(), [])
        self.browser.click_view(self.browser.wait_view(
            'MdTextButton', match=lambda v: v['Enabled'] == 'true' and v['Text'] == 'Cancel'))
        wait_for(lambda: not self.leftovers(), what='the unzipped add-on to go')
        self.assertEqual(self.installed(), [])
        head.close_window(self, head.window_of(self, page))

    def test_closed_window(self):
        page = self.click('/add-on.xpi')
        self.wait_prompt()
        head.close_window(self, head.window_of(self, page))
        wait_for(lambda: not self.leftovers(), what='the unzipped add-on to go')
        self.assertEqual(self.installed(), [])
        self.assertEqual(self.files(), [])

    def test_corrupt(self):
        page = self.click('/no-id.xpi')
        wait_for(lambda: 'no-id.xpi. This add-on could not be installed' in
                 self.browser.log_path.read_text(errors='replace'), what='the load error')
        wait_for(lambda: self.files() == [], what='the .xpi to go')
        head.close_window(self, head.window_of(self, page))

    def test_no_gesture(self):
        page = self.click('/add-on.xpi', gesture=False)
        # Chromium asks whether to keep it, and so its name isn't the last yet.
        wait_for(self.files, what='the download')
        # The prompt would open as the download completes, in under a second.
        time.sleep(2)
        self.assertFalse([v for v in self.browser.views('MdTextButton', Text='Add extension')
                          if v.visible])
        head.close_window(self, head.window_of(self, page))
        # Chromium leaves a download that waits for that answer.
        for name in self.files():
            (self.browser.home / 'Downloads' / name).unlink()

    def test_then_installs(self):
        page = self.click('/add-on.xpi')
        self.browser.accept_install_prompt()
        background = self.browser.extension_background(gecko_extension_id(GECKO_ID), timeout=30)
        wait_for(lambda: background.eval('self.started === true'), what='the background script')
        background.close()
        head.close_window(self, head.window_of(self, page))
        [info] = self.installed()
        self.assertNotEqual(info.pop('location'), 'UNPACKED')
        self.assertEqual(info, {'id': gecko_extension_id(GECKO_ID), 'state': 'ENABLED',
                                'isPrivate': False})
        self.assertEqual(self.files(), [])

        # Nothing in the profile names the site or the file. It's the last test,
        # by name, as the add-on stays installed.
        self.browser.quit()
        try:
            with contextlib.closing(
                    sqlite3.connect(self.browser.profile / 'Default' / 'History')) as history:
                self.assertEqual(history.execute('SELECT target_path FROM downloads').fetchall(), [])
                urls = [url for (url,) in history.execute('SELECT url FROM urls')]
            self.assertFalse([url for url in urls if self.server.url('/') in url])
            for name in ('Preferences', 'Secure Preferences'):
                file = self.browser.profile / 'Default' / name
                if file.exists():
                    self.assertNotIn('add-on.xpi', file.read_text())
        finally:
            self.browser.start()


class FirefoxForcedPrivateInstallTest(FirefoxPrivateInstallTest):
    """With a policy that allows only private windows, the add-on installs
    without the message that Chromium shows in a normal window."""

    prefs = {'incognito': {'mode_availability': 2}}

    def test_then_installs(self):
        # DevTools opens no tab here.
        page = Page(next(target for target in self.browser.targets()
                         if target['type'] == 'page'))
        page.call('Page.navigate', url=self.server.url('/'))
        page.wait_loaded('the page')
        page.eval("location.href = '/add-on.xpi'")
        self.browser.accept_install_prompt()
        self.browser.extension_background(gecko_extension_id(GECKO_ID), timeout=30).close()
        # The message comes after the background page's start.
        time.sleep(2)
        self.assertEqual(page.eval('1 + 1'), 2)
        self.assertEqual(self.files(), [])

    test_cancelled = test_closed_window = test_corrupt = test_no_gesture = None


if __name__ == '__main__':
    unittest.main()
