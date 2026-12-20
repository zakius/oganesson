"""Pouch, the read-it-later add-on, as a person uses it: its signed release .xpi
installs from a download, a click on its page action or Alt+Shift+S saves the
page into Other bookmarks/Pouch, and its popup lists the article and removes
it. The corpus runner (corpus.py) gives Pouch L4 when this passes.

The .xpi is the one that dubna's webextensions/corpus-extra.json pins by its
SHA-256, from the cache of dubna's tools/amo_corpus.py, which downloads it when
it isn't there yet. corpus.py names its own in OGANESSON_E2E_XPI."""

import json
import os
import sys
from pathlib import Path

from firefox.head import screen_pixels
from harness import BrowserTest, Server, wait_for
from test_firefox_add_ons import gecko_extension_id

DUBNA = Path(__file__).resolve().parents[2] / 'dubna'
GECKO_ID = 'pouch@smartrss'
POUCH = gecko_extension_id(GECKO_ID)
# The titles in Pouch's manifest, and the one it sets on a saved page.
TOOLBAR_TITLE = 'Pouch \u2014 save pages to read later'
UNSAVED_TITLE = 'Save to Pouch'
SAVED_TITLE = 'Article saved'
# The titles of the bookmarks of a URL in Other bookmarks/Pouch.
SAVED = '''(async () => {
    const titles = [];
    for (const folder of await browser.bookmarks.getChildren('unfiled_____')) {
        if (folder.title === 'Pouch' && !folder.url) {
            for (const bookmark of await browser.bookmarks.getChildren(folder.id)) {
                if (bookmark.url === %s) titles.push(bookmark.title);
            }
        }
    }
    return titles;
})()'''


def pouch_xpi():
    """The path of Pouch's pinned .xpi."""
    if 'OGANESSON_E2E_XPI' in os.environ:
        return Path(os.environ['OGANESSON_E2E_XPI'])
    sys.path.insert(0, str(DUBNA / 'tools'))
    import amo_corpus  # pylint: disable=import-outside-toplevel,import-error
    item = next(item for item in json.loads(amo_corpus.EXTRA.read_text())
                if item['id'] == GECKO_ID)
    if not amo_corpus.cached(amo_corpus.CACHE, item):
        amo_corpus.CACHE.mkdir(parents=True, exist_ok=True)
        amo_corpus.download(amo_corpus.CACHE, item)
    return amo_corpus.cache_path(amo_corpus.CACHE, item)


def article(title):
    return (200, {'Content-Type': 'text/html'},
            f'<!doctype html><title>{title}</title><h1>{title}</h1><p>Text'.encode())


def monochrome(picture):
    """Whether a picture has no strong colour: Pouch's saved and unsaved icons
    are black or white lines, and its manifest's icon is blue and pink."""
    return all(max(pixel) - min(pixel) < 40 for row in picture for pixel in row)


def differs(picture, other):
    """Whether two pictures of the button show other icons: a tint of the
    whole button, as under the mouse, changes each pixel less."""
    return any(abs(a - b) > 48 for row, other_row in zip(picture, other)
               for pixel, other_pixel in zip(row, other_row)
               for a, b in zip(pixel, other_pixel))


class PouchTest(BrowserTest):
    # The bundled uBlock Origin's button comes into the toolbar after the
    # start and narrows the location bar: a click would miss the page action.
    wait_ubo = True
    # Pouch loads its URL cleaning lists from GitHub before it is ready, and
    # waits up to 15 s for them: without the network it goes on at once.
    browser_args = ('--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',)

    @classmethod
    def setUpClass(cls):
        cls.server = Server({
            '/': (200, {'Content-Type': 'text/html'}, b'<p>add-ons</p>'),
            '/pouch.xpi': (200, {'Content-Type': 'application/x-xpinstall'},
                           pouch_xpi().read_bytes()),
            '/clicked': article('Saved with a click'),
            '/pressed': article('Saved with the shortcut'),
            '/removed': article('Removed in the popup'),
        })
        super().setUpClass()
        cls.browser.download(cls.server.url('/'), '/pouch.xpi')
        cls.browser.accept_install_prompt()
        cls.browser.extension_background(POUCH, timeout=30).close()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()

    def saved(self, url):
        background = self.browser.extension_background(POUCH)
        try:
            return background.eval(SAVED % json.dumps(url), gesture=False)
        finally:
            background.close()

    def page_action(self, title):
        return self.browser.wait_view('FirefoxPageActionView', timeout=30, ExtensionId=POUCH,
                                      TooltipText=title)

    def picture(self, title):
        """The page action's button as the screen shows it, once its tooltip
        is `title`. The mouse moves off it first: a hovered button is tinted."""
        self.browser.xdotool('mousemove', '650', '500')
        bounds = self.page_action(title).bounds
        return screen_pixels(self, bounds['x'], bounds['y'], bounds['width'], bounds['height'])

    def unsaved_picture(self):
        """The button with Pouch's unsaved icon. Before Pouch sets it, the
        button shows the manifest's icon under the same title."""
        def unsaved():
            picture = self.picture(UNSAVED_TITLE)
            return picture if monochrome(picture) and picture == self.picture(UNSAVED_TITLE) else None
        return wait_for(unsaved, timeout=30, what="Pouch's unsaved icon")

    def click_in_popup(self, popup, selector):
        """A real click on an element of the popup."""
        view = self.browser.wait_view('ExtensionViewViews')
        x, y = popup.eval(f'(() => {{ const r = document.querySelector({json.dumps(selector)})'
                          '.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()',
                          gesture=False)
        self.browser.xdotool('mousemove', str(view.bounds['x'] + int(x)),
                             str(view.bounds['y'] + int(y)), 'click', '1')

    def test_page_action_saves(self):
        url = self.server.url('/clicked')
        page = self.browser.new_tab(url)
        try:
            unsaved = self.unsaved_picture()
            self.assertEqual(self.saved(url), [])
            self.browser.click_view(self.page_action(UNSAVED_TITLE))
            wait_for(lambda: self.saved(url) == ['Saved with a click'], what='the bookmark')

            def saved_icon():
                picture = self.picture(SAVED_TITLE)
                return monochrome(picture) and differs(picture, unsaved)
            wait_for(saved_icon, what="Pouch's saved icon")
        finally:
            self.browser.close_target(page)

    def test_shortcut_saves(self):
        url = self.server.url('/pressed')
        page = self.browser.new_tab(url)
        try:
            self.unsaved_picture()
            self.browser.key('alt+shift+s')
            wait_for(lambda: self.saved(url) == ['Saved with the shortcut'], what='the bookmark')
            self.page_action(SAVED_TITLE)
        finally:
            self.browser.close_target(page)

    def test_popup_lists_and_removes(self):
        url = self.server.url('/removed')
        # Before the page: it opens tabs of its own, and the popup is about
        # the active one.
        toolbar_button = self.browser.toolbar_button(POUCH, TOOLBAR_TITLE)
        page = self.browser.new_tab(url)
        try:
            unsaved = self.unsaved_picture()
            self.browser.click_view(self.page_action(UNSAVED_TITLE))
            wait_for(lambda: self.saved(url) == ['Removed in the popup'], what='the bookmark')
            self.page_action(SAVED_TITLE)

            self.browser.click_view(toolbar_button)
            popup = self.browser.page(f'chrome-extension://{POUCH}/popup/popup.html')
            try:
                # The popup first shows a kept copy of its list, whose buttons
                # do nothing; its check mark for the page comes with the list.
                wait_for(lambda: popup.eval("!!document.querySelector('#save-page-button.saved')",
                                            gesture=False), what='the popup to know the page')
                item = f'.article:has(.article-content[href={json.dumps(url)}])'
                title = f'document.querySelector({json.dumps(item + " h3")})?.textContent'
                self.assertEqual(popup.eval(title, gesture=False), 'Removed in the popup')

                delete = f'{item} .delete-button'
                label = f'document.querySelector({json.dumps(delete)})?.textContent'
                self.assertEqual(popup.eval(label, gesture=False), '\u00d7')
                self.click_in_popup(popup, delete)
                # It asks on the same button, for 4 s.
                wait_for(lambda: popup.eval(label, gesture=False) == 'Remove?',
                         what='the question')
                self.click_in_popup(popup, delete)
                wait_for(lambda: popup.eval(f'!document.querySelector({json.dumps(item)})',
                                            gesture=False), what='the article to leave the list')
            finally:
                popup.close()
            wait_for(lambda: self.saved(url) == [], what='the bookmark to go')
            wait_for(lambda: not differs(self.picture(UNSAVED_TITLE), unsaved),
                     what="Pouch's unsaved icon again")
        finally:
            self.browser.close_target(page)
