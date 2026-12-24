"""What the ports of Firefox's tabs tests share: mochitest's hosts over HTTP
and HTTPS with the pages that these tests load, and the test's own steps
around an add-on that runs its whole test in its background."""

import tempfile
from pathlib import Path

from extension_test_utils import JS, FirefoxTest
from firefox import head
from harness import Page, Server, wait_for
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

    def run_background(self, background, finish=None, message=None, permissions=(), timeout=30,
                       **options):
        """An add-on whose background is the whole test: it loads, ends with
        notifyPass(`finish`) or sendMessage(`message`), and unloads."""
        manifest = {'permissions': list(permissions)} if permissions else {}
        extension = self.load_extension(manifest=manifest, background=background, **options)
        extension.startup()
        if finish:
            extension.await_finish(finish, timeout)
        else:
            extension.await_message(message, timeout)
        extension.unload()

    def groups_helper(self):
        return GroupsHelper(self)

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


class GroupsHelper:
    """What the tabGroups tests do with gBrowser outside of the add-on that
    they test: a second add-on's calls, which also see private windows."""

    def __init__(self, test):
        self.extension = test.load_extension(
            manifest={'permissions': ['tabs', 'tabGroups']},
            incognito_override='spanning',
            background=JS("""function () {
                browser.test.onMessage.addListener(async (api, method, ...args) => {
                    browser.test.sendMessage("result", await browser[api][method](...args));
                });
            }"""))
        self.extension.startup()
        self.unload = self.extension.unload

    def call(self, api, method, *args):
        """The answer of browser[api][method](...args)."""
        self.extension.send_message(api, method, *args)
        return self.extension.await_message('result')

    def open_tab(self, window_id=None):
        """openNewForegroundTab()"""
        window = {} if window_id is None else {'windowId': window_id}
        return self.call('tabs', 'create', {'url': 'https://example.com/?', **window})

    def open_window(self, incognito=False):
        """openNewBrowserWindow(): the window's ID, once it is in front."""
        window_id = self.call('windows', 'create', {'incognito': incognito})['id']
        wait_for(lambda: self.call('windows', 'getLastFocused')['id'] == window_id,
                 what='the new window in front')
        return window_id

    def group(self, tabs, **properties):
        """addTabGroup(): the group of `tabs`, all of one window."""
        group_id = self.call('tabs', 'group', {
            'tabIds': [tab['id'] for tab in tabs],
            'createProperties': {'windowId': tabs[0]['windowId']}})
        if properties:
            return self.call('tabGroups', 'update', group_id, properties)
        return self.call('tabGroups', 'get', group_id)
