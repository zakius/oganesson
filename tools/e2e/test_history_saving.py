"""Settings → Privacy's switches that stop saving history: each sets its
pref; with browsing history off, Firefox Sync's history switch is off and
greyed out, and back on when it is; with download history off, a download
isn't in the History database after quitting, while one from before is.
While browsing history isn't saved, a closed tab can still be reopened, as
long as the switch that keeps closed tabs in memory is on.

Chromium's predictors (dubna/patches/predictor-learning.patch) write down the
sites visited and the text typed to get there only with page preloading on and
history saved. With either off, nothing is added and what is there goes at the
next start. The address bar's shortcuts (the text typed and the address it
opened) are history too: written only while history is saved, and gone at the
next start when it isn't.
"""

import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from harness import BrowserTest, Server, wait_for
from test_firefox_sync import FIND

# Reads and restores recently closed tabs: chrome.sessions goes through the
# same TabRestoreService as Ctrl+Shift+T.
MANIFEST = {'manifest_version': 3, 'name': 'History saving test', 'version': '1',
            'permissions': ['tabs', 'sessions'],
            'background': {'service_worker': 'background.js'}}


class HistorySavingTest(BrowserTest):

    @classmethod
    def setUpClass(cls):
        cls.downloads = Path(tempfile.mkdtemp(prefix='oganesson-downloads-'))
        cls.extension = Path(tempfile.mkdtemp(prefix='oganesson-history-saving-'))
        (cls.extension / 'manifest.json').write_text(json.dumps(MANIFEST))
        (cls.extension / 'background.js').write_text('')
        cls.browser_args = (f'--load-extension={cls.extension}',)
        cls.prefs = {'download': {'default_directory': str(cls.downloads),
                                  'prompt_for_download': False}}
        cls.server = Server({f'/{name}': (200, {
            'Content-Type': 'application/octet-stream',
            'Content-Disposition': f'attachment; filename="{name}"'}, b'data')
            for name in ('kept.bin', 'unsaved.bin')} | {
                '/closed.html': (200, {'Content-Type': 'text/html'}, b'<title>closed</title>')})
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        shutil.rmtree(cls.downloads)
        shutil.rmtree(cls.extension)

    def privacy(self):
        page = self.browser.new_tab('chrome://settings/privacy')
        wait_for(lambda: page.eval(f"!!({FIND})('settings-history-saving')"),
                 what='the history switches')
        return page

    def pref(self, page, name):
        page.eval(f"chrome.settingsPrivate.getPref({json.dumps(name)})"
                  ".then(p => window.lastPref = p.value)")
        wait_for(lambda: page.eval('window.lastPref !== undefined'), what=name)
        value = page.eval('window.lastPref')
        page.eval('delete window.lastPref')
        return value

    def toggle(self, page, switch):
        page.eval(f"({FIND})('settings-history-saving').shadowRoot"
                  f".querySelector('#{switch}').click()")

    def sync_history(self, page):
        types = page.eval(f"({FIND})('settings-firefox-sync').firefoxSync_.types") or []
        return next(t for t in types if t['name'] == 'history')

    def download(self, name):
        # A tab opened only for a download closes itself.
        self.browser.new_tab(self.server.url(f'/{name}'))
        wait_for(lambda: (self.downloads / name).exists(), what=name)

    def test_1_browsing_history_switch_blocks_history_sync(self):
        page = self.privacy()
        self.assertFalse(self.pref(page, 'history.saving_disabled'))
        self.toggle(page, 'browsingHistory')
        wait_for(lambda: self.pref(page, 'history.saving_disabled'), what='the pref')

        sync = self.browser.new_tab('chrome://settings/people')
        wait_for(lambda: sync.eval(
            f"!!({FIND})('settings-firefox-sync')?.firefoxSync_?.types"), what='Sync types')
        history = self.sync_history(sync)
        self.assertTrue(history['blocked'])
        self.assertFalse(history['enabled'])

        self.toggle(page, 'browsingHistory')
        wait_for(lambda: not self.sync_history(sync).get('blocked'), what='history sync back')
        self.assertTrue(self.sync_history(sync)['enabled'])
        self.assertFalse(self.pref(page, 'history.saving_disabled'))

    def test_2_download_history_switch(self):
        self.download('kept.bin')
        page = self.privacy()
        self.toggle(page, 'downloadHistory')
        wait_for(lambda: self.pref(page, 'oganesson.downloads.saving_disabled'),
                 what='the pref')
        self.download('unsaved.bin')
        # The History database is written by the time the browser quits.
        self.browser.quit()
        with sqlite3.connect(self.browser.profile / 'Default/History') as db:
            saved = {Path(row[0]).name for row in db.execute('SELECT target_path FROM downloads')}
        self.browser.start()
        self.assertEqual(saved, {'kept.bin'})

    def run_js(self, body):
        page = self.browser.page('background.js')
        wait_for(lambda: page.eval('typeof self.chrome?.sessions') == 'object', what='the extension APIs')
        return page.eval(f'(async () => {{ {body} }})()')

    def close_and_reopen(self):
        """Whether a tab closed just now can be reopened."""
        url = self.server.url('/closed.html')
        return self.run_js(f"""
            const url = {json.dumps(url)};
            const tab = await chrome.tabs.create({{url}});
            while ((await chrome.tabs.get(tab.id)).status !== 'complete')
                await new Promise(r => setTimeout(r, 100));
            await chrome.tabs.remove(tab.id);
            const closed = await chrome.sessions.getRecentlyClosed();
            if (!closed.length || closed[0].tab?.url !== url) return false;
            const restored = await chrome.sessions.restore();
            await chrome.tabs.remove(restored.tab.id);
            return true;""")

    def test_3_closed_tabs_in_memory(self):
        page = self.privacy()
        switch = f"({FIND})('settings-history-saving').shadowRoot.querySelector('#keepClosedTabs')"
        self.assertTrue(page.eval(f'{switch}.hidden'))
        self.assertTrue(self.close_and_reopen(), 'with history saved')
        self.toggle(page, 'browsingHistory')
        wait_for(lambda: self.pref(page, 'history.saving_disabled'), what='the pref')
        wait_for(lambda: not page.eval(f'{switch}.hidden'), what='the closed tabs switch')
        self.assertTrue(self.pref(page, 'oganesson.history.keep_closed_tabs'))
        self.assertTrue(self.close_and_reopen(), 'kept in memory')

        self.toggle(page, 'keepClosedTabs')
        wait_for(lambda: not self.pref(page, 'oganesson.history.keep_closed_tabs'),
                 what='the pref')
        self.assertFalse(self.close_and_reopen(), 'kept nowhere')
        self.toggle(page, 'keepClosedTabs')
        self.toggle(page, 'browsingHistory')


class HistoryPrefs:
    """For a BrowserTest: reads the profile's prefs, and turns the saving of
    history on and off as Settings does."""

    def pref(self, name):
        prefs = self.browser.profile_prefs()
        for key in name.split('.'):
            prefs = prefs.get(key, {})
        return prefs.get('value')

    def set_history_saving(self, saved):
        page = self.browser.new_tab('chrome://settings/privacy')
        wait_for(lambda: page.eval("typeof chrome.settingsPrivate") == 'object', what='settings')
        page.eval(f"chrome.settingsPrivate.setPref('history.saving_disabled', {json.dumps(not saved)})")
        self.browser.close_target(page)
        wait_for(lambda: self.pref('history.saving_disabled') == (not saved), what='the pref')


class PredictorLearningTest(HistoryPrefs, BrowserTest):
    """Steps run in order and build on each other: what the first one learns
    is there for the second to delete."""

    # Preloading on (NetworkPredictionOptions::kStandard), once uBlock Origin,
    # which turns it off by default, lets it.
    prefs = {'net': {'network_prediction_options': 0}}
    wait_ubo = True

    @classmethod
    def setUpClass(cls):
        cls.server = Server({f'/{name}': (200, {'Content-Type': 'text/html'},
                                          f'<title>{name}</title>'.encode())
                             for name in ('linked', 'typed')})
        # Each step has a host of its own, named as the predictors keep it.
        cls.browser_args = (f'--host-resolver-rules=MAP *.localhost:80 127.0.0.1:{cls.server.port}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()

    def set_preloading(self, on):
        ubo = self.browser.ubo_background()
        ubo.eval(f"µBlock.changeUserSettings('prefetchingDisabled', {json.dumps(not on)})")
        ubo.close()
        wait_for(lambda: (self.pref('net.network_prediction_options') == 0) == on,
                 what=f'preloading {on}')


    def visit(self, host):
        """Opens a page of `host`, then another by typing its address. The
        profile's first page starts loading the predictors, which record
        nothing until that is done, so the second waits for it."""
        page = self.browser.new_tab(f'http://{host}/linked')
        wait_for(lambda: page.eval("document.title == 'linked'"
                                   " && document.readyState == 'complete'"), what='the page')
        self.in_memory()
        self.browser.key('ctrl+l')
        self.browser.xdotool('type', '--delay', '40', f'{host}/typed')
        self.browser.wait_view('OmniboxResultView')
        self.browser.key('Return')
        wait_for(lambda: page.eval("document.title == 'typed'"
                                   " && document.readyState == 'complete'"), what='the typed page')
        self.browser.close_target(page)

    def in_memory(self):
        """What the predictors hold, from chrome://predictors: the hosts
        visited, and the addresses typed."""
        page = self.browser.new_tab('chrome://predictors')
        wait_for(lambda: page.eval("document.readyState == 'complete'"), what='chrome://predictors')
        ask = ("import('chrome://resources/js/cr.js')"
               ".then(cr => cr.sendWithPromise('request{}PredictorDb'))")
        # Without its key, a predictor is still loading.
        def rows(predictor, key):
            return wait_for(lambda: (answer := page.eval(ask.format(predictor))).get(key) is not None
                            and answer, what=predictor)[key]
        hosts = {row['main_frame_host'] for row in rows('ResourcePrefetch', 'origin_db')}
        typed = {row['url'] for row in rows('AutocompleteAction', 'db')}
        self.browser.close_target(page)
        return hosts, typed

    def wait_learned(self, host):
        def learned():
            hosts, typed = self.in_memory()
            return host in hosts and f'http://{host}/typed' in typed
        wait_for(learned, interval=0.5, what=f'{host} in the predictors')

    def on_disk(self):
        """The rows of every table of the predictors' database that has any,
        but the one with the schema's version. Read from a copy: the browser
        keeps the file locked."""
        with tempfile.TemporaryDirectory() as folder:
            for path in (self.browser.profile / 'Default').glob('Network Action Predictor*'):
                shutil.copy(path, folder)
            with closing(sqlite3.connect(Path(folder) / 'Network Action Predictor')) as db:
                tables = [name for name, in db.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'")]
                self.assertIn('resource_prefetch_predictor_host_redirect', tables)
                self.assertIn('network_action_predictor', tables)
                rows = {table: [str(row) for row in db.execute(f'SELECT * FROM "{table}"')]
                        for table in tables}
        return {table: found for table, found in rows.items()
                if found and table != 'resource_prefetch_predictor_metadata'}

    def test_1_learns_with_preloading_on_and_history_saved(self):
        self.set_preloading(True)
        self.visit('learned.localhost')
        self.wait_learned('learned.localhost')
        # Written 30 s after the first change.
        def written():
            try:
                rows = self.on_disk()
            except sqlite3.DatabaseError:  # copied in the middle of a write
                return False
            return ('learned.localhost' in str(rows.get('resource_prefetch_predictor_host_redirect'))
                    and 'learned.localhost' in str(rows.get('network_action_predictor')))
        wait_for(written, timeout=60, interval=1, what='the rows on disk')

    def check_nothing_kept(self, host):
        """After a restart, what was learned before is gone, and a visit to
        `host` adds nothing."""
        self.browser.quit()
        self.browser.start()
        self.visit(host)
        self.assertEqual(self.in_memory(), (set(), set()))
        self.browser.quit()
        rows = self.on_disk()
        self.browser.start()
        self.assertEqual(rows, {})

    def test_2_nothing_with_history_not_saved(self):
        self.set_history_saving(False)
        self.assertEqual(self.pref('net.network_prediction_options'), 0)
        self.check_nothing_kept('unsaved.localhost')

    def test_3_nothing_with_preloading_off(self):
        self.set_history_saving(True)
        self.visit('again.localhost')
        self.wait_learned('again.localhost')
        self.set_preloading(False)
        self.check_nothing_kept('off.localhost')



class AddressBarShortcutsTest(HistoryPrefs, BrowserTest):
    """Steps run in order and in one browser: what the first one saves is there
    for the second to delete."""

    @classmethod
    def setUpClass(cls):
        cls.server = Server({'/typed': (200, {'Content-Type': 'text/html'}, b'<title>typed</title>')})
        cls.browser_args = (f'--host-resolver-rules=MAP *.localhost:80 127.0.0.1:{cls.server.port}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()

    def type_address(self, host):
        page = self.browser.new_tab('about:blank')
        self.browser.key('ctrl+l')
        self.browser.xdotool('type', '--delay', '40', f'{host}/typed')
        self.browser.wait_view('OmniboxResultView')
        self.browser.key('Return')
        wait_for(lambda: page.eval("document.title == 'typed'"
                                   " && document.readyState == 'complete'"), what='the typed page')
        self.browser.close_target(page)

    def on_disk(self):
        """The addresses in the Shortcuts database, or None when the copy
        caught a write half done. Read from a copy: the browser keeps the file
        locked."""
        with tempfile.TemporaryDirectory() as folder:
            for path in (self.browser.profile / 'Default').glob('Shortcuts*'):
                shutil.copy(path, folder)
            try:
                with closing(sqlite3.connect(Path(folder) / 'Shortcuts')) as db:
                    return {url for url, in db.execute('SELECT url FROM omni_box_shortcuts')}
            except sqlite3.DatabaseError:
                return None

    def save(self, host):
        """Types `host`'s address until its shortcut is on disk: after a start,
        the address bar drops shortcuts until it has loaded its database. The
        database's writes run in order, so any write before this one is on
        disk too."""
        url = f'http://{host}/typed'
        def saved():
            self.type_address(host)
            try:
                return wait_for(lambda: url in (self.on_disk() or ()), timeout=5, interval=0.5,
                                what=url)
            except AssertionError:
                return False
        wait_for(saved, timeout=60, interval=0, what=f'the shortcut to {url} on disk')

    def test_1_saved_with_history_saved(self):
        self.save('saved.localhost')

    def test_2_nothing_with_history_not_saved(self):
        self.set_history_saving(False)
        self.type_address('unsaved.localhost')
        # A shortcut saved with history back on is written after any the
        # unsaved page might have written.
        self.set_history_saving(True)
        self.save('marker.localhost')
        # Polled: a copy can catch the marker's write half done.
        expected = {'http://saved.localhost/typed', 'http://marker.localhost/typed'}
        wait_for(lambda: self.on_disk() == expected, timeout=10, interval=0.5,
                 what=f'exactly {expected} on disk')

        # At the next start with history not saved, the stored ones go once
        # the address bar has loaded them.
        self.set_history_saving(False)
        self.browser.quit()
        self.browser.start()
        self.type_address('later.localhost')
        wait_for(lambda: self.on_disk() == set(), timeout=30, interval=0.5,
                 what='the stored shortcuts deleted')
        self.browser.quit()
        rows = self.on_disk()
        self.browser.start()
        self.assertEqual(rows, set())

if __name__ == '__main__':
    unittest.main()
