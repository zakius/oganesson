"""Tampermonkey as a person uses it: its signed release .xpi installs from a
download, its popup opens the dashboard and the editor, and a script written
and saved in the editor runs on a page, where it reads one of the page's own
variables. Its background answers only pages whose address starts with
moz-extension:, so without zakius/dubna#460 its popup and dashboard stay
empty.

The .xpi is the one that dubna's webextensions/corpus.json pins by its SHA-256,
from the cache of dubna's tools/amo_corpus.py, which downloads it when it isn't
there yet."""

import json
import sys
from pathlib import Path

from harness import BrowserTest, Page, Server, wait_for
from test_firefox_add_ons import gecko_extension_id

DUBNA = Path(__file__).resolve().parents[2] / 'dubna'
GECKO_ID = 'firefox@tampermonkey.net'
TAMPERMONKEY = gecko_extension_id(GECKO_ID)
SCRIPT = '''// ==UserScript==
// @name         Marks the page
// @namespace    https://example.com/
// @version      1.0
// @match        http://127.0.0.1/*
// @grant        unsafeWindow
// ==/UserScript==
document.documentElement.dataset.userscript = unsafeWindow.pageValue;
'''
# Clicks the innermost shown element with the text; false when there is none.
CLICK_TEXT = '''(text => {
    const found = [...document.querySelectorAll('*')].reverse().find(
        element => element.offsetWidth && element.textContent.trim() === text);
    found?.click();
    return !!found;
})(%s)'''


def tampermonkey_xpi():
    """The path of Tampermonkey's pinned .xpi."""
    sys.path.insert(0, str(DUBNA / 'tools'))
    import amo_corpus  # pylint: disable=import-outside-toplevel,import-error
    item = next(item for item in json.loads(amo_corpus.CORPUS.read_text())
                if item['id'] == GECKO_ID)
    if not amo_corpus.cached(amo_corpus.CACHE, item):
        amo_corpus.CACHE.mkdir(parents=True, exist_ok=True)
        amo_corpus.download(amo_corpus.CACHE, item)
    return amo_corpus.cache_path(amo_corpus.CACHE, item)


class TampermonkeyTest(BrowserTest):
    # Its button comes into the toolbar after the start and moves the others.
    wait_ubo = True
    # The tab that Tampermonkey opens once installed stays off the network.
    browser_args = ('--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',)

    @classmethod
    def setUpClass(cls):
        cls.server = Server({
            '/': (200, {'Content-Type': 'text/html'}, b'<!doctype html><title>Page</title><script>var pageValue = "ran"</script>'),
            '/tampermonkey.xpi': (200, {'Content-Type': 'application/x-xpinstall'},
                                  tampermonkey_xpi().read_bytes()),
        })
        super().setUpClass()
        cls.browser.download(cls.server.url('/'), '/tampermonkey.xpi')
        cls.browser.accept_install_prompt()
        cls.browser.extension_background(TAMPERMONKEY, timeout=30).close()
        # Its own site, which comes to the front whenever it is ready.
        cls.browser.close_target(Page(wait_for(
            lambda: next((t for t in cls.browser.targets()
                          if t['url'].startswith('https://www.tampermonkey.net/')), None),
            timeout=30, what="Tampermonkey's installed page")))

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()

    def choose_in_popup(self, text):
        popup = self.browser.open_popup(TAMPERMONKEY)
        wait_for(lambda: popup.eval(CLICK_TEXT % json.dumps(text)), what=f'{text!r} in the popup')

    def options_page(self, condition, what):
        """Tampermonkey's options page, once `condition` is true in one."""
        prefix = f'chrome-extension://{TAMPERMONKEY}/options.html'

        def find():
            for target in self.browser.targets():
                if target['url'].startswith(prefix):
                    page = Page(target)
                    if page.eval(condition):
                        return page
                    page.close()
            return None
        return wait_for(find, timeout=30, what=what)

    def test_dashboard_and_new_script(self):
        page = self.browser.new_tab(self.server.url('/'))
        self.choose_in_popup('Dashboard')
        dashboard = self.options_page("document.body?.innerText.includes('Installed Userscripts')",
                                      'the dashboard')
        self.assertEqual(dashboard.eval('location.protocol'), 'moz-extension:')
        page.call('Page.bringToFront')
        self.choose_in_popup('Create a new script...')
        editor = self.options_page("location.hash.includes('new-user-script') "
                                   "&& !!document.querySelector('.CodeMirror')", 'the editor')
        editor.call('Page.bringToFront')
        editor.click('.CodeMirror')
        self.browser.key('ctrl+a')
        editor.call('Input.insertText', text=SCRIPT)
        self.browser.key('ctrl+s')
        # A saved script goes back to the dashboard, which lists it.
        wait_for(lambda: editor.eval("location.hash.includes('nav=dashboard') "
                                     "&& document.body.innerText.includes('Marks the page')"),
                 what='the saved script in the dashboard')
        page = self.browser.new_tab(self.server.url('/'))
        wait_for(lambda: page.eval('document.documentElement?.dataset.userscript') == 'ran',
                 what='the saved script to run')
