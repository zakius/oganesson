"""A click on the button of a Firefox add-on with Manifest V3 that has no access
to the page's site (dubna#497): its content scripts run in the page, and its
onClicked fires, as in Firefox. Firefox's own test of this is
firefox/browser_ext_activeScript.py."""

import json
import time
import unittest

from extension_test_utils import JS, FirefoxTest
from firefox import head
from firefox.head_contentscript import developer_private, set_site_access
from harness import wait_for

HTML = {'Content-Type': 'text/html; charset=utf-8'}
FRAMES = b'<!DOCTYPE html><body>page<iframe src="/frame"></iframe><iframe src="http://other.test/frame"></iframe>'
# Every script leaves its name in its own frame's document.
MARK = 'document.documentElement.dataset.ran = (document.documentElement.dataset.ran || "") + "%s ";'


class ActiveScriptsTest(FirefoxTest):
    hosts = ('page.test', 'other.test')
    routes = {
        '/page': (200, HTML, FRAMES),
        '/frame': (200, HTML, b'<!DOCTYPE html><body>frame'),
    }

    def add_on(self, version=3, access='ON_CLICK', permissions=('activeTab', 'scripting'), **action):
        extension = self.load_extension(
            manifest={
                'manifest_version': version,
                'permissions': list(permissions),
                'action' if version == 3 else 'browser_action': {'default_area': 'navbar', **action},
                'content_scripts': [{'matches': ['*://*/*'], 'all_frames': True, 'run_at': f'document_{point}',
                                     'js': [f'{point}.js']} for point in ('idle', 'end', 'start')],
            },
            background=JS('''function background() {
              (browser.action || browser.browserAction).onClicked.addListener(
                () => browser.test.sendMessage("clicked"));
              browser.test.onMessage.addListener(async () => {
                await browser.scripting.registerContentScripts([{
                  id: "late", js: ["late.js"], matches: ["*://*/*"], persistAcrossSessions: false}]);
                browser.test.sendMessage("registered");
              });
            }'''),
            files={'popup.html': '<!DOCTYPE html><body>popup',
                   **{f'{name}.js': MARK % name for name in ('start', 'end', 'idle', 'late')}})
        extension.startup()
        if access:
            set_site_access(self, extension, access)
        return extension

    def open_page(self):
        page = self.open_tab('http://page.test/page')
        wait_for(lambda: page.eval('frames.length == 2 && document.readyState == "complete"'), what='the page')
        # The scripts of an add-on with access have run by now.
        time.sleep(0.5)
        return page

    def click(self, extension):
        self.browser.click_view(self.browser.toolbar_button(extension.id))

    def ran(self, page):
        """What ran in the page, in its own frame and in the other site's."""
        other = self.browser.page('other.test/frame')
        try:
            read = 'document.documentElement.dataset.ran || ""'
            return (page.eval(read), page.eval(f'frames[0].eval({json.dumps(read)})'), other.eval(read))
        finally:
            other.close()

    def test_click(self):
        extension = self.add_on()
        page = self.open_page()
        self.assertEqual(self.ran(page), ('', '', ''))
        self.click(extension)
        extension.await_message('clicked', timeout=10)
        wait_for(lambda: self.ran(page) == ('start end idle ', 'start end idle ', ''), what='the scripts')
        # Once in a page.
        self.click(extension)
        extension.await_message('clicked', timeout=10)
        time.sleep(0.5)
        self.assertEqual(self.ran(page)[0], 'start end idle ')
        # The access ends with the page.
        self.load_url(page, 'http://page.test/page?2')
        time.sleep(0.5)
        self.assertEqual(self.ran(page), ('', '', ''))

    def test_registered_script(self):
        extension = self.add_on()
        extension.send_message('register')
        extension.await_message('registered')
        page = self.open_page()
        self.click(extension)
        extension.await_message('clicked', timeout=10)
        wait_for(lambda: self.ran(page)[0].split() and set(self.ran(page)[0].split()) ==
                 {'start', 'end', 'idle', 'late'}, what='the scripts')

    def test_popup(self):
        extension = self.add_on(default_popup='popup.html')
        page = self.open_page()
        self.click(extension)
        self.browser.page('popup.html').close()
        wait_for(lambda: self.ran(page)[0] == 'start end idle ', what='the scripts')

    def test_with_access(self):
        """The scripts of an add-on with access have run already."""
        extension = self.add_on(access=None)
        page = self.open_page()
        self.assertEqual(self.ran(page), ('start end idle ',) * 3)
        self.click(extension)
        extension.await_message('clicked', timeout=10)
        time.sleep(0.5)
        self.assertEqual(self.ran(page), ('start end idle ',) * 3)

    def test_site_granted_later(self):
        """On a site that the user grants the scripts run at load, not at the click."""
        extension = self.add_on(access='ON_SPECIFIC_SITES')
        page = self.open_page()
        developer_private(self, 'addHostPermission', extension.id, 'http://page.test/*')
        self.load_url(page, 'http://page.test/page')
        wait_for(lambda: self.ran(page)[0] == 'start end idle ', what='the scripts')
        self.click(extension)
        extension.await_message('clicked', timeout=10)
        time.sleep(0.5)
        self.assertEqual(self.ran(page)[0], 'start end idle ')


if __name__ == '__main__':
    unittest.main()
