"""What the ports of Firefox's tabs tests share: mochitest's hosts over HTTP
and HTTPS with the pages that these tests load, and the test's own steps
around an add-on that runs its whole test in its background."""

import tempfile
from pathlib import Path

from extension_test_utils import FirefoxTest
from firefox import head
from harness import Page, Server
from test_browser_traffic import certificate

HTML = {'Content-Type': 'text/html'}
ROUTES = {
    '/': (200, HTML, b'<!DOCTYPE html><title>mochitest index /</title><p>index'),
    f'{head.DIR}file_dummy.html': (200, HTML, head.FILE_DUMMY_HTML),
    f'{head.DIR}context.html': (200, HTML, head.CONTEXT_HTML),
    f'{head.DIR}file_iframe_document.html': (200, HTML, b'<!DOCTYPE html><iframe src="/"></iframe>'),
}


class TabsTest(FirefoxTest):
    https_hosts = ('example.com', 'example.net', 'example.org')
    # The first rule that matches a host counts, and one without a port
    # matches every port: `hosts` names port 80, and host_rules port 443.
    hosts = ('mochi.test', *(f'{host}:80' for host in https_hosts))
    routes = ROUTES

    @classmethod
    def setUpClass(cls):
        folder = Path(tempfile.mkdtemp(prefix='oganesson-tabs-'))
        cls.https = Server(cls.routes, tls=certificate(folder, 'example.com'))
        cls.host_rules = tuple(f'MAP {host}:443 127.0.0.1:{cls.https.port}'
                               for host in cls.https_hosts)
        cls.browser_args = (*cls.browser_args, '--ignore-certificate-errors')
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.https.stop()

    def run_background(self, background, finish=None, message=None, permissions=(), **options):
        """An add-on whose background is the whole test: it loads, ends with
        notifyPass(`finish`) or sendMessage(`message`), and unloads."""
        manifest = {'permissions': list(permissions)} if permissions else {}
        extension = self.load_extension(manifest=manifest, background=background, **options)
        extension.startup()
        if finish:
            extension.await_finish(finish)
        else:
            extension.await_message(message)
        extension.unload()

    def open_foreground_tab(self, url):
        """openNewForegroundTab(), and removeTab() when the test ends: its
        page. The add-on may have closed it."""
        page = self.open_tab(url)
        self.addCleanup(self.remove_tab, page)
        return page

    def remove_tab(self, page):
        """BrowserTestUtils.removeTab(), if the tab is still open."""
        if any(target['id'] == page.id for target in self.browser.targets()):
            self.browser.close_target(page)

    def select_tab(self, page):
        """gBrowser.selectedTab = tab."""
        self.browser.browser_call('Target.activateTarget', targetId=page.id)

    def only_tab(self):
        """The browser's first tab, while it has no other."""
        tabs = [target for target in self.browser.targets() if target['type'] == 'page']
        self.assertEqual(len(tabs), 1, 'one tab')
        return Page(tabs[0])
