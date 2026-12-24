"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_webrequest_filter.html.

The add-ons' code is Firefox's, as it is. The test's page is a secure one for
the browser, as in test_ext_webrequest_background_events.py, which also says why
example.txt has a CORS header. The add-on ignores favicons.

What differs: a request that isn't a page's, such as those for a service
worker's script and by the worker, has the origin that makes it as its
originUrl, since the browser process knows no more. Firefox gives the page's and
the worker's addresses."""

import random

from extension_test_utils import JS
from firefox.head import png
from firefox.head_mochitest import DIR, MochitestTest
from firefox.head_webrequest import WebRequestTest, make_extension
from harness import wait_for

PNG = (200, {'Content-Type': 'image/png'}, png(10))


def events(**listener_filter):
    """Every event, for the requests that `listener_filter` matches."""
    filters = {'urls': ['<all_urls>'], **listener_filter}
    return {
        'onBeforeRequest': [filters],
        'onBeforeSendHeaders': [filters, ['requestHeaders']],
        'onSendHeaders': [filters, ['requestHeaders']],
        'onBeforeRedirect': [filters],
        'onHeadersReceived': [filters, ['responseHeaders']],
        'onResponseStarted': [filters],
        'onCompleted': [filters, ['responseHeaders']],
        'onErrorOccurred': [filters],
    }


class WebRequestFilterTest(WebRequestTest):
    browser_args = (*MochitestTest.browser_args,
                    '--unsafely-treat-insecure-origin-as-secure=http://mochi.test:8888')
    routes = {
        '/example.txt': (404, {'Access-Control-Allow-Origin': '*'}, b''),
        f'{DIR}/file_image_good.png': PNG,
        f'{DIR}/file_image_bad.png': PNG,
        f'{DIR}/webrequest_worker.js': (200, {'Content-Type': 'text/javascript'}, b'''"use strict";

fetch("https://example.com/example.txt");
'''),
    }

    def setUp(self):
        super().setUp()
        self.in_page('''globalThis.testWindow =
            open("about:blank", "_blank", "width=100,height=100"); 0''')
        self.addCleanup(self.in_page, 'testWindow.close()')

        # Fetch the windowId and tabId we need to filter with WebRequest.
        extension = self.load_extension(
            manifest={
                'permissions': [
                    'tabs',
                ],
            },
            background=JS(r'''function background() {
      browser.tabs.query({currentWindow: true}).then(tabs => {
        let tab = tabs.find(tab => tab.active);
        let {windowId} = tab;

        browser.test.log(`current window ${windowId} tabs: ${JSON.stringify(tabs.map(tab => [tab.id, tab.url]))}`);
        browser.test.sendMessage("windowData", {windowId, tabId: tab.id});
      });
    }'''))
        extension.startup()
        self.window_data = extension.await_message('windowData')
        extension.unload()

    def start(self, listener_filter, expect, **others):
        extension = make_extension(self, events(**listener_filter))
        extension.startup()
        self.set_expected(extension, expect, **{'origin': self.href, **others})
        return extension

    def open_and_close_window(self, url):
        """A new window of the page's, which loads `url`."""
        self.in_page(f'''globalThis.newWindow =
            open("{url}", "_blank", "width=100,height=100"); 0''')
        wait_for(lambda: self.in_page('newWindow.location.href != "about:blank" && '
                                      'newWindow.document.readyState == "complete"'),
                 what=f'{url} to load')
        self.in_page('newWindow.close()')

    def test_01_webRequest_filter_window(self):
        extension = self.start({'windowId': self.window_data['windowId']}, {
            'file_image_bad.png': {
                'type': 'main_frame',
            },
        })

        # We should not get events for a new window load.
        self.open_and_close_window('file_image_good.png')

        # We should not get background events.
        self.register_worker('webrequest_worker.js?test0')

        # We should get events for the reload.
        self.in_page('testWindow.location = "file_image_bad.png"')
        extension.await_message('done')

        self.unregister_worker()
        extension.unload()

    def test_02_webRequest_filter_tab(self):
        img = f'file_image_good.png?r={random.random()}'
        extension = self.start({'tabId': self.window_data['tabId']}, {
            'file_image_good.png': {
                'type': 'main_frame',
            },
        })

        # We should not get events for a new window load.
        self.open_and_close_window(img)

        # We should not get background events.
        self.register_worker('webrequest_worker.js?test1')

        # We should get events for the reload.
        self.in_page(f'testWindow.location = "{img}"')
        extension.await_message('done')

        self.unregister_worker()
        extension.unload()

    def test_03_webRequest_filter_background(self):
        extension = self.start({'tabId': -1}, {
            'webrequest_worker.js': {
                'type': 'script',
            },
            'example.txt': {
                'status': 404,
                'events': ['onBeforeRequest', 'onBeforeSendHeaders', 'onSendHeaders',
                           'onHeadersReceived', 'onResponseStarted'],
                'optional_events': ['onCompleted', 'onErrorOccurred'],
                'type': 'xmlhttprequest',
            },
        }, origin='http://mochi.test:8888/')

        # We should not get events for a window.
        self.in_page('testWindow.location = "file_image_bad.png"')

        # We should get events for the background page.
        self.register_worker('webrequest_worker.js?test2')
        extension.await_message('done')
        self.unregister_worker()
        extension.unload()
