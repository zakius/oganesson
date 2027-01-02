"""browserSettings.zoomSiteSpecific (dubna#577): while a Firefox add-on has it
off, a zoom is the tab's own, as in Firefox. The page's zoom is its
devicePixelRatio. Each test has sites of its own, as the browser saves a site's
zoom."""

import json
import threading
import time
import unittest

from extension_test_utils import JS, FirefoxTest
from firefox import head
from harness import wait_for

TESTS = ('own', 'navigate', 'pending', 'change', 'remove', 'events', 'website', 'chrome')
PAGE = (200, {'Content-Type': 'text/html'}, b'<!doctype html><title>Page</title>')
# Runs the calls that a test sends, and keeps the zoom events.
CALLS = '''
  const changes = [];
  api.tabs.onZoomChange.addListener(change => changes.push(change));
  const call = async (path, args) => {
    if (path == "changes") {
      return changes.splice(0);
    }
    const names = path.split(".");
    const method = names.pop();
    return names.reduce((object, name) => object[name], api)[method](...args);
  };
'''


class TabZoomTest(FirefoxTest):
    hosts = tuple(f'{name}.example.{end}' for name in TESTS for end in ('com', 'org'))
    routes = {'/page': PAGE}
    BACKGROUND = JS(f'''function background() {{
      const api = browser;
      {CALLS}
      browser.test.onMessage.addListener(async (path, ...args) => {{
        browser.test.sendMessage("result", (await call(path, args)) ?? null);
      }});
    }}''')

    def setUp(self):
        super().setUp()
        self.opened = []
        self.addCleanup(self.close_opened)

    def close_opened(self):
        ids = {target['id'] for target in self.browser.targets()}
        for page in self.opened:
            if page.id in ids:
                self.browser.close_target(page)

    def open(self, url):
        page = self.open_tab(url)
        self.opened.append(page)
        return page

    def add_on(self):
        extension = self.load_extension(
            manifest={'permissions': ['tabs', 'browserSettings', '<all_urls>']},
            background=self.BACKGROUND, incognito_override='spanning')
        extension.startup()
        return extension

    @staticmethod
    def call(extension, path, *args):
        extension.send_message(path, *args)
        return extension.await_message('result')

    def set_site_specific(self, extension, value):
        """set(), or clear() for None."""
        setting = 'browserSettings.zoomSiteSpecific'
        done = (self.call(extension, f'{setting}.clear', {}) if value is None
                else self.call(extension, f'{setting}.set', {'value': value}))
        self.assertIs(done, True)

    def tab_id(self, extension, page):
        page.eval(f'document.title = {json.dumps(page.id)}', gesture=False)
        return wait_for(lambda: self.call(extension, 'tabs.query', {'title': page.id}),
                        what="the tab's title")[0]['id']

    def set_zoom(self, extension, page, factor):
        self.call(extension, 'tabs.setZoom', self.tab_id(extension, page), factor)

    @staticmethod
    def zoom(page):
        return round(page.eval('devicePixelRatio', gesture=False), 2)

    def check_zoom(self, *expected):
        """Each page of `expected`, (page, zoom) pairs, has its zoom, and no
        other one follows."""
        zooms = [zoom for _, zoom in expected]
        wait_for(lambda: [self.zoom(page) for page, _ in expected] == zooms,
                 what=f'the zooms {zooms}')
        time.sleep(0.5)
        self.assertEqual([self.zoom(page) for page, _ in expected], zooms)

    def select(self, page):
        self.browser.browser_call('Target.activateTarget', targetId=page.id)
        wait_for(lambda: page.eval('document.visibilityState', gesture=False) == 'visible',
                 what='the tab to show')

    def press(self, page, key):
        """A zoom shortcut in `page`, in the browser's only window."""
        self.select(page)
        self.browser.key(key)


class FirefoxTabZoomTest(TabZoomTest):
    """What zoomSiteSpecific: false does, and how it ends."""

    def test_zoom_is_the_tabs_own(self):
        """A zoom by an add-on or the keyboard leaves the site's other tabs
        alone, in this window, another and a private one, and new tabs."""
        url = 'http://own.example.com/page'
        first, second = self.open(url), self.open(url)
        extension = self.add_on()
        self.set_site_specific(extension, False)
        self.set_zoom(extension, first, 1.5)
        self.check_zoom((first, 1.5), (second, 1))
        self.press(second, 'ctrl+equal')
        self.check_zoom((first, 1.5), (second, 1.1))

        other, private = head.open_window(self), head.open_private_window(self)
        self.opened += [other, private]
        for page in (other, private):
            self.load_url(page, url)
        self.check_zoom((first, 1.5), (second, 1.1), (other, 1), (private, 1))
        self.set_zoom(extension, private, 2)
        self.check_zoom((first, 1.5), (second, 1.1), (other, 1), (private, 2))
        self.set_zoom(extension, other, 3)
        self.check_zoom((first, 1.5), (second, 1.1), (other, 3), (private, 2))
        self.check_zoom((self.open(url), 1))
        extension.unload()

    def test_navigation(self):
        """The tab's zoom stays through navigations. A tab without one has the
        default zoom, also on a site with a saved zoom."""
        here, there = (f'http://navigate.example.{end}/page' for end in ('com', 'org'))
        extension = self.add_on()
        saved = self.open(there)
        self.set_zoom(extension, saved, 2)
        self.check_zoom((saved, 2))
        self.set_site_specific(extension, False)
        zoomed, plain = self.open(here), self.open(here)
        # The scope that the tab has already, which changes nothing.
        self.call(extension, 'tabs.setZoomSettings', self.tab_id(extension, zoomed),
                  {'mode': 'automatic', 'scope': 'per-tab'})
        self.set_zoom(extension, zoomed, 1.5)
        for url in (there, here, there):
            for page in (zoomed, plain):
                self.load_url(page, url)
            self.check_zoom((zoomed, 1.5), (plain, 1))
            zoomed.eval('window.kept = true', gesture=False)
        # The page before comes back from the back/forward cache, which it
        # entered at 1.5.
        self.set_zoom(extension, zoomed, 1.75)
        self.check_zoom((zoomed, 1.75))
        zoomed.back()
        wait_for(lambda: zoomed.eval('location.href') == here, what='the page before')
        self.assertIs(zoomed.eval('window.kept'), True)
        self.check_zoom((zoomed, 1.75))
        # The saved zoom is still there for the setting's end.
        self.set_site_specific(extension, None)
        zoomed.back()
        wait_for(lambda: zoomed.eval('location.href') == there, what='the page before that')
        self.check_zoom((zoomed, 2), (self.open(there), 2))
        extension.unload()

    def test_zoom_while_another_site_loads(self):
        """A zoom during a navigation isn't the next site's saved one."""
        here, there = (f'http://pending.example.{end}/page' for end in ('com', 'org'))
        extension = self.add_on()
        saved = self.open(there)
        self.set_zoom(extension, saved, 2)
        self.set_site_specific(extension, False)
        page = self.open(here)
        tab_id = self.tab_id(extension, page)
        asked, answer = threading.Event(), threading.Event()
        self.addCleanup(answer.set)

        def slow(_headers):
            asked.set()
            answer.wait(20)
            return PAGE
        self.server.routes['/slow'] = slow
        self.call(extension, 'tabs.update', tab_id, {'url': there.replace('/page', '/slow')})
        self.assertTrue(asked.wait(15), 'the request')
        self.call(extension, 'tabs.setZoom', tab_id, 1.25)
        self.check_zoom((page, 1.25))
        answer.set()
        wait_for(lambda: page.eval('location.pathname', gesture=False) == '/slow',
                 what='the next page')
        self.check_zoom((page, 1.25))
        extension.unload()

    def test_setting_changes(self):
        """The setting changes no open page. After clear() a tab takes its
        site's zoom when the user goes to it, zooms it or navigates."""
        url = 'http://change.example.com/page'
        first, second = self.open(url), self.open(url)
        extension = self.add_on()
        self.set_zoom(extension, first, 1.5)
        self.check_zoom((first, 1.5), (second, 1.5))
        self.set_site_specific(extension, False)
        self.check_zoom((first, 1.5), (second, 1.5))
        # A page that loads now doesn't read the site's zoom.
        self.load_url(second, url)
        self.check_zoom((first, 1.5), (second, 1))
        self.set_zoom(extension, second, 2)

        self.set_site_specific(extension, None)
        self.check_zoom((first, 1.5), (second, 2))
        self.select(first)
        self.check_zoom((first, 1.5), (second, 2))
        self.select(second)
        self.check_zoom((first, 1.5), (second, 1.5))

        self.set_site_specific(extension, False)
        self.set_zoom(extension, second, 2)
        self.set_site_specific(extension, None)
        self.set_zoom(extension, second, 1.25)
        self.check_zoom((first, 1.25), (second, 1.25))

        self.set_site_specific(extension, False)
        self.set_zoom(extension, second, 2)
        self.set_site_specific(extension, None)
        self.load_url(second, url)
        self.check_zoom((first, 1.25), (second, 1.25))
        extension.unload()

    def test_removal(self):
        """The add-on's removal ends it as clear() does."""
        url = 'http://remove.example.com/page'
        first, second = self.open(url), self.open(url)
        extension = self.add_on()
        self.set_site_specific(extension, False)
        self.set_zoom(extension, second, 2)
        extension.unload()
        self.check_zoom((first, 1), (second, 2))
        self.load_url(second, url)
        self.check_zoom((first, 1), (second, 1))
        self.press(second, 'ctrl+equal')
        self.check_zoom((first, 1.1), (second, 1.1))

    def test_scope(self):
        """getZoomSettings() and onZoomChange name the scope of the setting."""
        page = self.open('http://events.example.com/page')
        extension = self.add_on()
        tab_id = self.tab_id(extension, page)
        factor = 1
        for value, scope in ((False, 'per-tab'), (True, 'per-origin'), (False, 'per-tab'),
                             (None, 'per-origin')):
            self.set_site_specific(extension, value)
            settings = {'mode': 'automatic', 'scope': scope, 'defaultZoomFactor': 1}
            self.assertEqual(self.call(extension, 'tabs.getZoomSettings', tab_id), settings)
            self.call(extension, 'changes')
            self.call(extension, 'tabs.setZoom', tab_id, factor + 0.5)
            self.assertEqual(
                wait_for(lambda: self.call(extension, 'changes'), what='onZoomChange'),
                [{'tabId': tab_id, 'oldZoomFactor': factor, 'newZoomFactor': factor + 0.5,
                  'zoomSettings': settings}])
            factor += 0.5
        extension.unload()


class SiteZoomTest(TabZoomTest):
    """Zoom while no add-on has the setting off, which stays Chromium's, and a
    Chrome extension beside an add-on that has."""
    MANIFEST = {'manifest_version': 2, 'name': 'Chrome zoom', 'version': '1.0',
                'permissions': ['tabs', '<all_urls>'],
                'background': {'scripts': ['background.js']}}

    def test_website(self):
        """The keyboard's zoom is the site's, in each of its tabs."""
        url = 'http://website.example.com/page'
        first, second = self.open(url), self.open(url)
        self.press(second, 'ctrl+equal')
        self.check_zoom((first, 1.1), (second, 1.1), (self.open(url), 1.1))
        self.load_url(first, 'http://website.example.org/page')
        # Chromium gives a hidden tab its new site's zoom when it shows.
        self.select(first)
        self.check_zoom((first, 1), (second, 1.1))
        self.press(second, 'ctrl+0')
        self.check_zoom((second, 1))

    def chrome_extension(self):
        """A function that calls a Chrome extension's API."""
        folder = self.browser.root / 'chrome-zoom'
        folder.mkdir(exist_ok=True)
        (folder / 'manifest.json').write_text(json.dumps(self.MANIFEST))
        (folder / 'background.js').write_text(f'''const api = chrome;
            {CALLS}
            // Manifest V2's chrome.tabs takes callbacks.
            self.run = (path, ...args) => path == "changes" ? call(path, args)
                : new Promise((resolve, reject) => call(path, [...args, result =>
                    chrome.runtime.lastError ? reject(chrome.runtime.lastError.message)
                                             : resolve(result ?? null)]).catch(reject));''')
        extension_id = self.browser.pipe_call('Extensions.loadUnpacked', path=str(folder))['id']
        background = self.browser.extension_background(extension_id)
        self.addCleanup(background.close)
        wait_for(lambda: background.eval('typeof self.run') == 'function', what='the extension')
        return lambda *args: background.eval(f'self.run({", ".join(map(json.dumps, args))})')

    @staticmethod
    def zoom_events(chrome):
        """The Chrome extension's onZoomChange events since the last call:
        (tab, old zoom, new zoom, scope)."""
        return [(change['tabId'], round(change['oldZoomFactor'], 2),
                 round(change['newZoomFactor'], 2), change['zoomSettings']['scope'])
                for change in chrome('changes')]

    def test_chrome_extension(self):
        url = 'http://chrome.example.com/page'
        chrome = self.chrome_extension()
        first, second = self.open(url), self.open(url)
        first.eval("document.title = 'first'", gesture=False)
        tab = wait_for(lambda: chrome('tabs.query', {'title': 'first'}), what='the tab')[0]['id']
        by_site = {'mode': 'automatic', 'scope': 'per-origin', 'defaultZoomFactor': 1}
        by_tab = {**by_site, 'scope': 'per-tab'}

        chrome('tabs.setZoom', tab, 1.5)
        self.check_zoom((first, 1.5), (second, 1.5))
        self.assertEqual(chrome('tabs.getZoomSettings', tab), by_site)
        self.assertEqual([event for event in self.zoom_events(chrome) if event[1] != event[2]],
                         [(tab, 1, 1.5, 'per-origin')])
        # Its own per-tab scope ends when the tab goes to another site.
        chrome('tabs.setZoomSettings', tab, {'scope': 'per-tab'})
        chrome('tabs.setZoom', tab, 2)
        self.check_zoom((first, 2), (second, 1.5))
        self.assertEqual(chrome('tabs.getZoomSettings', tab), by_tab)
        self.load_url(first, 'http://chrome.example.org/page')
        self.select(first)  # as in test_website
        self.check_zoom((first, 1), (second, 1.5))
        self.assertEqual(chrome('tabs.getZoomSettings', tab), by_site)

        # While an add-on has the setting off, its zoom is the tab's own too,
        # and the end of its own scope saves none for the site.
        extension = self.add_on()
        self.set_site_specific(extension, False)
        third = self.open('http://chrome.example.org/page')
        chrome('changes')
        chrome('tabs.setZoom', tab, 1.25)
        self.check_zoom((first, 1.25), (third, 1))
        # Chromium also tells of the site's other tabs, whose zoom stays.
        events = self.zoom_events(chrome)
        self.assertEqual([event for event in events if event[1] != event[2]],
                         [(tab, 1, 1.25, 'per-origin')])
        self.assertEqual({event[1:3] for event in events if event[0] != tab} - {(1, 1)}, set())
        self.assertEqual(chrome('tabs.getZoomSettings', tab), by_site)
        chrome('tabs.setZoomSettings', tab, {'scope': 'per-tab'})
        chrome('tabs.setZoom', tab, 2)
        self.check_zoom((first, 2), (third, 1))
        chrome('tabs.setZoomSettings', tab, {})
        self.check_zoom((first, 1.25), (third, 1))
        extension.unload()
        self.check_zoom((self.open('http://chrome.example.org/page'), 1))
        # A tab that follows its site again is news only if its zoom changes.
        chrome('changes')
        self.select(third)
        self.check_zoom((first, 1.25), (third, 1))
        self.assertEqual(self.zoom_events(chrome), [])
        self.select(first)
        self.check_zoom((first, 1), (third, 1))
        self.assertIn((tab, 1, 1, 'per-origin'), self.zoom_events(chrome))


class PrerenderZoomTest(TabZoomTest):
    """A page that loads ahead, for which uBlock Origin has to let pages
    preload (test_prerender.py)."""
    prefs = {'net': {'network_prediction_options': 0}}
    wait_ubo = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ubo = cls.browser.ubo_background()
        ubo.eval("µBlock.changeUserSettings('prefetchingDisabled', false)")
        ubo.close()

    def test_prerendered_page(self):
        """It has the default zoom of a tab without one, not the site's."""
        extension = self.add_on()
        saved = self.open(self.server.url('/page'))
        self.set_zoom(extension, saved, 2)
        self.check_zoom((saved, 2))
        self.set_site_specific(extension, False)
        rules = json.dumps({'prerender': [{'source': 'list', 'urls': ['/next'],
                                           'eagerness': 'immediate'}]})
        html = {'Content-Type': 'text/html'}
        self.server.routes['/start'] = (
            200, html, f'<script type="speculationrules">{rules}</script>'.encode())
        # The page says its zoom itself: DevTools ends a prerender.
        self.server.routes['/next'] = (200, html, b"""<!doctype html><script>
            setTimeout(() => fetch(`/zoom/${document.prerendering}/${devicePixelRatio}`), 1000);
            </script>""")
        self.browser.browser_call('Target.createTarget', url=self.server.url('/start'))
        zooms = wait_for(lambda: [path for path in self.server.requests
                                  if path.startswith('/zoom/')], what="the page's zoom")
        self.assertEqual(zooms, ['/zoom/true/1'])
        extension.unload()


if __name__ == '__main__':
    unittest.main()
