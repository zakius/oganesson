"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_webRequest.js.

The add-on's code is Firefox's (head_webrequest.py). Left out: test_subframe,
whose page is in a HiddenFrame of Firefox's own code."""

import random

from firefox.head import close_window, open_new_browser_window, window_of
from firefox.head_mochitest import HTML
from firefox.head_webrequest import WebRequestTest, make_extension

PATH = '/browser/browser/components/extensions/test/browser/file_dummy.html'
DUMMY = f'http://mochi.test:8888{PATH}'
HEADERS = {
    'request': {
        'add': {
            'X-WebRequest-request': 'text',
            'X-WebRequest-request-binary': 'binary',
        },
        'modify': {
            'user-agent': 'WebRequest',
        },
        'remove': ['accept-encoding'],
    },
    'response': {
        'add': {
            'X-WebRequest-response': 'text',
            'X-WebRequest-response-binary': 'binary',
        },
        'modify': {
            'server': 'WebRequest',
            'content-type': 'text/html; charset=utf-8',
        },
        'remove': ['connection'],
    },
}
URLS = {'urls': ['http://mochi.test/browser/*']}
EVENTS = {
    'onBeforeRequest': [URLS, ['blocking']],
    'onBeforeSendHeaders': [URLS, ['blocking', 'requestHeaders']],
    'onSendHeaders': [URLS, ['requestHeaders']],
    'onHeadersReceived': [URLS, ['blocking', 'responseHeaders']],
    'onCompleted': [URLS, ['responseHeaders']],
}


class BrowserWebRequestTest(WebRequestTest):
    routes = {
        PATH: (200, {**HTML, 'Connection': 'close'},
               b'<!DOCTYPE HTML>\n<html><body><p>This is a test page</p></body></html>\n'),
    }

    def check_new_tab(self, name):
        extension = make_extension(self, EVENTS)
        extension.startup()
        self.set_expected(extension, {
            'file_dummy.html': {
                'type': 'main_frame',
                'headers': HEADERS,
            },
        })
        tab = self.open_tab(f'{DUMMY}?{name}={random.random()}')
        extension.await_message('done')
        extension.unload()
        return tab

    def test_01_newWindow(self):
        window = open_new_browser_window(self)
        tab = self.check_new_tab('newWindow')
        self.is_(window_of(self, tab), window, 'the tab is in the new window')
        close_window(self, window)

    def test_02_newTab(self):
        # again, in this window
        self.browser.close_target(self.check_new_tab('newTab'))
