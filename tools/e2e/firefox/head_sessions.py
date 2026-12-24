"""Firefox's browser/components/extensions/test/browser/head_sessions.js, and
the windows that its sessions tests open and close.

DevTools closes a window tab by tab, and Chromium lists a closed window with
one tab as a closed tab. So an add-on of this file's own opens each window with
two tabs or more, and closes it as one."""

import json

from harness import wait_for


class Windows:
    """Opens and closes windows with an add-on. BrowserTestUtils's
    openNewBrowserWindow() and closeWindow()."""

    def __init__(self, test):
        self.test = test
        self.extension = test.load_extension(
            manifest={'permissions': ['tabs', 'sessions']},
            background='browser.test.sendMessage("ready");')
        self.extension.startup()
        self.extension.await_message('ready')

    def eval(self, source):
        """The value of `source`, the body of an async function."""
        worker = self.test.browser.extension_background(self.extension.id)
        try:
            return worker.eval(f'(async () => {{ {source} }})()')
        finally:
            worker.close()

    def open(self, urls):
        """A new window with a tab at each of `urls`, once they have loaded:
        its windowId."""
        window_id = self.eval(f'return (await browser.windows.create({{url: {json.dumps(urls)}}})).id;')

        def loaded():
            tabs = self.tabs(window_id)
            return len(tabs) == len(urls) and all(
                tab['status'] == 'complete' and tab.get('url') == url
                for tab, url in zip(tabs, urls))
        wait_for(loaded, what='the new window to load')
        return window_id

    def tabs(self, window_id):
        return self.eval(f'return browser.tabs.query({{windowId: {window_id}}});')

    def close(self, window_id):
        self.eval(f'await browser.windows.remove({window_id});')
        wait_for(lambda: self.eval('return (await browser.windows.getAll())'
                                   f'.every(window => window.id != {window_id});'),
                 what='the window to close')

    def open_and_close(self, urls):
        self.close(self.open(urls))

    def recently_closed(self):
        return self.eval('return browser.sessions.getRecentlyClosed();')


def only_new_items(recently_closed, initial):
    """onlyNewItemsFilter(), after recordInitialTimestamps() of `initial`."""
    timestamps = [item['lastModified'] for item in initial]
    return [item for item in recently_closed if item['lastModified'] not in timestamps]


def check_window(test, window):
    """checkWindow()."""
    for prop in ('focused', 'incognito', 'alwaysOnTop'):
        test.is_(window[prop], False, f'closed window has the expected value for {prop}')
    for prop in ('state', 'type'):
        test.is_(window[prop], 'normal', f'closed window has the expected value for {prop}')


def check_tab(test, tab, window_id, incognito):
    """checkTab()."""
    for prop in ('highlighted', 'active', 'pinned'):
        test.is_(tab[prop], False, f'closed tab has the expected value for {prop}')
    test.is_(tab['windowId'], window_id, 'closed tab has the expected value for windowId')
    test.is_(tab['incognito'], incognito, 'closed tab has the expected value for incognito')


def check_recently_closed(test, recently_closed, expected_count, window_id, incognito=False):
    """checkRecentlyClosed()."""
    session_ids = set()
    test.is_(len(recently_closed), expected_count,
             'the expected number of closed tabs/windows was found')
    for item in recently_closed:
        if 'window' in item:
            session_ids.add(item['window']['sessionId'])
            check_window(test, item['window'])
        elif 'tab' in item:
            session_ids.add(item['tab']['sessionId'])
            check_tab(test, item['tab'], window_id, incognito)
    test.is_(len(session_ids), expected_count, 'each item has a unique sessionId')
