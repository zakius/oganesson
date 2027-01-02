"""The file name in downloads.onCreated, a pause before the server answers, and
private downloads in webRequest and proxy.onRequest (dubna#553)."""
import threading
import unittest

from extension_test_utils import JS, FirefoxTest
from firefox import head
from harness import wait_for

BACKGROUND = JS('''function background() {
    const events = [], requests = [];
    const note = name => data => { events.push([name, data]); };
    browser.downloads.onCreated.addListener(note("created"));
    browser.downloads.onChanged.addListener(note("changed"));
    browser.webRequest.onBeforeRequest.addListener(
        ({url, incognito, type}) => { requests.push(["webRequest", url, incognito, type]); },
        {urls: ["<all_urls>"]});
    browser.proxy.onRequest.addListener(
        ({url, incognito}) => { requests.push(["proxy", url, incognito]); },
        {urls: ["<all_urls>"]});
    const calls = {
        events: id => events.filter(([, data]) => data.id == id),
        newest: () => events.filter(([name]) => name == "created").at(-1)?.[1].id,
        requests: path => requests.filter(([, url]) => new URL(url).pathname == path),
    };
    browser.test.onMessage.addListener(async (name, ...args) => {
        const call = calls[name] || browser.downloads[name];
        try {
            browser.test.sendMessage("result", {result: await call(...args)});
        } catch (error) {
            browser.test.sendMessage("result", {error: error.message});
        }
    });
    browser.test.sendMessage("ready");
}''')


class FirefoxDownloadEventsTest(FirefoxTest):
    hosts = ('download.test',)  # A local address never goes to a proxy.
    prefs = {'download': {'prompt_for_download': False}}
    # Lets the server answer.
    answer = threading.Event()

    def waiting(headers):
        FirefoxDownloadEventsTest.answer.wait(30)
        return 200, {'Content-Type': 'text/plain'}, b'text'

    routes = {
        '/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><a href="/named">file</a>'),
        '/named': (200, {'Content-Type': 'text/plain',
                         'Content-Disposition': 'attachment; filename="named.txt"'}, b'text'),
        '/folder/wait%20here.txt': waiting, '/folder/wait here.txt': waiting, '/wait': waiting,
        '/private.txt': (200, {'Content-Type': 'text/plain'}, b'text'),
    }

    @classmethod
    def tearDownClass(cls):
        cls.answer.set()
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        self.answer.clear()
        self.extension = self.load_extension(
            manifest={'permissions': ['downloads', 'webRequest', 'proxy', '<all_urls>']},
            background=BACKGROUND, incognito_override='spanning')
        self.extension.startup()
        self.extension.await_message('ready')

    def call(self, *args):
        self.extension.send_message(*args)
        answer = self.extension.await_message('result')
        self.assertNotIn('error', answer)
        return answer.get('result')

    def item(self, download_id):
        return self.call('search', {'id': download_id})[0]

    def wait_complete(self, download_id):
        wait_for(lambda: self.item(download_id)['state'] == 'complete', what='the download')

    def path(self, *names):
        return str((self.browser.home / 'Downloads').joinpath(*names))

    def test_page_download(self):
        for name in ('named.txt', 'named (1).txt'):
            # A page may start only one download by itself.
            page = self.open_tab(self.server.url('/'))
            before = self.call('newest')
            page.eval('document.querySelector("a").click()')
            download_id = wait_for(lambda: self.call('newest') != before and self.call('newest'),
                                   what='onCreated')
            self.wait_complete(download_id)
            created, *changes = self.call('events', download_id)
            self.assertEqual((created[0], created[1]['filename']), ('created', self.path(name)))
            self.assertEqual(self.item(download_id)['filename'], self.path(name))
            if created[1]['state'] == 'in_progress':
                self.assertEqual(
                    [change['state'] for _, change in changes if 'state' in change],
                    [{'previous': 'in_progress', 'current': 'complete'}])
            self.assertEqual([kind for kind, _ in changes if kind == 'created'], [])
            self.browser.close_target(page)
        self.extension.unload()

    def test_name_and_pause_before_the_answer(self):
        for options, name in (({'url': self.server.url('/folder/wait%20here.txt')},
                               ('wait here.txt',)),
                              ({'url': self.server.url('/wait'), 'filename': 'sub/own.txt'},
                               ('sub', 'own.txt'))):
            with self.subTest(name=name):
                self.answer.clear()
                download_id = self.call('download', options)
                [[kind, created]] = self.call('events', download_id)
                self.assertEqual((kind, created['filename'], created['state']),
                                 ('created', self.path(*name), 'in_progress'))

                self.call('pause', download_id)
                item = self.item(download_id)
                self.assertEqual(
                    [item[key] for key in ('state', 'paused', 'canResume', 'error', 'filename')],
                    ['interrupted', True, True, 'USER_CANCELED', self.path(*name)])
                self.assertEqual([change['paused'] for _, change in self.call(
                    'events', download_id)[1:] if 'paused' in change],
                                 [{'previous': False, 'current': True}])
                self.call('resume', download_id)
                item = self.item(download_id)
                self.assertEqual((item['state'], item['paused']), ('in_progress', False))

                self.answer.set()
                self.wait_complete(download_id)
                self.assertEqual(self.item(download_id)['filename'], self.path(*name))
        self.extension.unload()

    def test_paused_when_the_answer_comes(self):
        download_id = self.call('download', {'url': self.server.url('/wait'),
                                             'filename': 'paused.txt'})
        self.call('pause', download_id)
        self.answer.set()
        # It stays paused, and goes on when the add-on says so.
        wait_for(lambda: self.item(download_id)['mime'] == 'text/plain', what="the server's answer")
        item = self.item(download_id)
        self.assertEqual((item['state'], item['paused']), ('interrupted', True))
        self.call('resume', download_id)
        self.wait_complete(download_id)
        self.extension.unload()

    def test_private_download(self):
        """From the add-on's normal background, with and without a private
        window."""
        for window in (False, True):
            url = 'http://download.test/private.txt'
            download_id = self.call('download', {'url': url, 'incognito': True})
            self.browser.answer_save_dialog()
            self.wait_complete(download_id)
            # The add-on is asked for a download's proxy twice, where Firefox asks once.
            requests = self.call('requests', '/private.txt')
            self.assertEqual(requests[:2],
                             [['proxy', url, True], ['webRequest', url, True, 'other']])
            self.assertEqual([request for request in requests if not request[2]], [])
            self.assertEqual(len([name for name, *_ in requests if name == 'webRequest']),
                             1 + window)
            if not window:
                page = head.open_private_window(self)
        head.close_window(self, head.window_of(self, page))
        self.extension.unload()


if __name__ == '__main__':
    unittest.main()
