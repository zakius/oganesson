"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sessions_getRecentlyClosed_tabs.js.

The add-ons' code is Firefox's, as it is. Web pages take the place of Firefox's
about: pages, and what an open tab has comes from the tabs API of another
add-on. The window of the host permission's part has a second tab
(head_sessions.py).

Left out:
- `lastAccessed`, which Chromium's closed tabs don't have.
- `selected`, which Chromium gives and Firefox doesn't.
- test_sessions_get_recently_closed_for_loading_non_web_controlled_blank_page:
  Chromium doesn't keep a closed tab that never loaded a page.
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head_sessions
from harness import wait_for

HTML = {'Content-Type': 'text/html'}
BACKGROUND = '''async function background() {
    browser.test.onMessage.addListener(async msg => {
      if (msg == "check-sessions") {
        let recentlyClosed = await browser.sessions.getRecentlyClosed();
        browser.test.sendMessage("recentlyClosed", recentlyClosed);
      }
    });
  }'''


class SessionsGetRecentlyClosedTabsTest(FirefoxTest):

    hosts = ('example.com',)
    routes = {f'/{name}': (200, HTML, f'<!DOCTYPE html><title>{name} title</title>'.encode())
              for name in ('robots', 'mozilla', 'config', 'buildconfig', 'testpage')}

    def expected_tab_info(self, tab):
        """expectedTabInfo()."""
        return {prop: tab.get(prop) or None for prop in ('url', 'title', 'favIconUrl')}

    def check_tab_info(self, expected, actual):
        """checkTabInfo()."""
        for prop, value in expected.items():
            self.is_(actual.get(prop) or None, value,
                     f'Expected value found for {prop} of tab object.')

    def recently_closed(self, extension):
        extension.send_message('check-sessions')
        return extension.await_message('recentlyClosed')

    def test_01_sessions_get_recently_closed_tabs(self):
        base = 'http://example.com/'
        windows = head_sessions.Windows(self)
        extension = self.load_extension(
            manifest={
                'permissions': ['sessions', 'tabs'],
            },
            background=JS(BACKGROUND))

        window_id = windows.open([base + 'robots', base + 'testpage', base + 'buildconfig'])
        page = self.browser.page(base + 'robots')
        for name in ('mozilla', 'config'):
            self.load_url(page, base + name)

        # Ensure that getRecentlyClosed returns correct results after the back
        # button has been used.
        page.eval('history.back(); 0')
        wait_for(lambda: page.eval('location.href') == base + 'mozilla'
                 and page.eval('document.readyState') == 'complete', what='the page before')
        page.close()
        wait_for(lambda: windows.tabs(window_id)[0]['title'] == 'mozilla title',
                 what="the tab's title")

        expected_tabs = [self.expected_tab_info(tab) for tab in windows.tabs(window_id)]

        extension.startup()

        # Test with a closed tab.
        self.browser.close_target(self.browser.page(base + 'buildconfig'))

        recently_closed = self.recently_closed(extension)
        self.check_tab_info(expected_tabs.pop(), recently_closed[0]['tab'])

        # Test with a closed window containing tabs.
        windows.close(window_id)

        tab_infos = self.recently_closed(extension)[0]['window']['tabs']
        self.is_(len(tab_infos), 2, 'Expected number of tabs in closed window.')
        for expected, tab_info in zip(expected_tabs, tab_infos):
            self.check_tab_info(expected, tab_info)

        extension.unload()

        # Test without tabs and host permissions.
        extension = self.load_extension(
            manifest={
                'permissions': ['sessions'],
            },
            background=JS(BACKGROUND))
        extension.startup()

        tab_infos = self.recently_closed(extension)[0]['window']['tabs']
        self.is_(len(tab_infos), 2, 'Expected number of tabs in closed window.')
        for tab_info in tab_infos:
            for prop in expected_tabs[0]:
                self.is_(tab_info.get(prop), None,
                         f'{prop} of tab object is undefined without tabs permission.')

        extension.unload()

        # Test with host permission.
        window_id = windows.open([base + 'testpage', base + 'robots'])
        expected_tab = self.expected_tab_info(windows.tabs(window_id)[0])
        windows.close(window_id)

        extension = self.load_extension(
            manifest={
                'permissions': ['sessions', 'http://example.com/*'],
            },
            background=JS(BACKGROUND))
        extension.startup()

        tab_info = self.recently_closed(extension)[0]['window']['tabs'][0]
        self.check_tab_info(expected_tab, tab_info)

        extension.unload()
        windows.extension.unload()
