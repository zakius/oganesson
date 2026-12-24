"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_webrequest_basic.html.

The add-ons' code is Firefox's, but for where a `redirect` happens
(head_webrequest.py). Each test has an add-on of its own. What differs:
- The add-on ignores favicons in every test, not only in some.
- The tab that another add-on opens (test_webRequest_tabId_browser) has no
  originUrl. Firefox gives the other add-on's moz-extension: address; Chromium
  hides an origin that the add-on has no access to.
- cached: an image that the page already has comes from the page's own memory
  here, without a request, so test_webRequest_checkCached starts in a new tab,
  as every test does. It also fills the cache itself, so that it can run
  alone."""

import json
import random

from extension_test_utils import JS
from firefox.head import png
from firefox.head_mochitest import DIR, HTML
from firefox.head_webrequest import WebRequestTest, make_extension

CACHED = {'Cache-Control': 'max-age=600'}
SCRIPT = {'Content-Type': 'text/javascript'}


def return_headers(headers):
    values = {name.lower(): value for name, value in headers.items()}
    return 200, {'Content-Type': 'text/plain'}, json.dumps(values).encode()


class WebRequestBasicTest(WebRequestTest):
    routes = {
        f'{DIR}/file_style_good.css': (200, {'Content-Type': 'text/css'}, b'''#test {
  color: red;
}
'''),
        f'{DIR}/file_image_good.png': (200, {'Content-Type': 'image/png', **CACHED}, png(10)),
        f'{DIR}/file_script_good.js': (200, {**SCRIPT, **CACHED}, b'''"use strict";

window.success = window.success ? window.success + 1 : 1;

{
  let scripts = document.getElementsByTagName("script");
  let url = new URL(scripts[scripts.length - 1].src);
  let flag = url.searchParams.get("q");
  if (flag) {
    window.postMessage(flag, "*");
  }
}
'''),
        f'{DIR}/file_script_xhr.js': (200, SCRIPT, b'''"use strict";

var request = new XMLHttpRequest();
request.open(
  "get",
  "http://mochi.test:8888/tests/toolkit/components/extensions/test/mochitest/xhr_resource",
  false
);
request.send();
'''),
        # Headers for the test of headers to change and to remove.
        f'{DIR}/file_script_nonexistent.js':
            (404, {'Content-Type': 'text/plain', 'Connection': 'close'}, b''),
        f'{DIR}/file_WebRequest_page3.html': (200, HTML, b'<!DOCTYPE HTML>\n<html></html>\n'),
        f'{DIR}/redirection.sjs': (302, {'Location': './dummy_page.html'}, b''),
        f'{DIR}/return_headers.sjs': return_headers,
    }

    def expect(self, expect, **others):
        """The add-on, with what it may see from the test's own page."""
        extension = make_extension(self)
        extension.startup()
        self.set_expected(extension, expect, **{'origin': self.href, **others})
        return extension

    # `expect` is a set of test values used by the background script.
    #
    # type: type of request action
    # events: optional, If defined only the events listed are expected for the
    #         request. If undefined, all events except onErrorOccurred
    #         and onBeforeRedirect are expected.  Must be in order received.
    # redirect: url to redirect to during onBeforeRequest
    # status: number    expected status during onHeadersReceived, 200 default
    # cancel: event in which we return cancel=true.  cancelled message is sent.
    # cached: expected fromCache value, default is false, checked in onCompletion
    # headers: request or response headers to modify
    # origin: The expected originUrl, a default origin can be passed for all files

    def check_cancel_and_redirect(self, kind, suffix, add, query=''):
        """The page asks for file_KIND_bad, which the add-on cancels, and for
        file_KIND_redirect, which it redirects to file_KIND_good."""
        request_type = 'stylesheet' if kind == 'style' else kind
        extension = self.expect({
            f'file_{kind}_bad.{suffix}': {
                'type': request_type,
                'events': ['onBeforeRequest', 'onErrorOccurred'],
                'cancel': 'onBeforeRequest',
            },
            f'file_{kind}_redirect.{suffix}': {
                'type': request_type,
                'events': ['onBeforeRequest', 'onBeforeRedirect'],
                'optional_events': ['onHeadersReceived'],
                'redirect': f'file_{kind}_good.{suffix}',
            },
            f'file_{kind}_good.{suffix}': {
                'type': request_type,
            },
        })
        self.in_page(f'{add}("file_{kind}_bad.{suffix}")')
        extension.await_message('cancelled')
        # We redirect to the good one, which completes the test.
        self.in_page(f'{add}("file_{kind}_redirect.{suffix}{query}")')
        extension.await_message('done')
        extension.unload()

    def test_01_webRequest_links(self):
        self.check_cancel_and_redirect('style', 'css', 'addStylesheet',
                                       f'?nocache={random.random()}')

    def test_02_webRequest_images(self):
        self.check_cancel_and_redirect('image', 'png', 'addImage')

    def await_test1(self):
        """promiseWindowEvent("message", "test1"), whose event comes later."""
        self.in_page('''globalThis.message = new Promise(resolve => {
            addEventListener("message", event => {
              if (event.data === "test1") {
                resolve(event.data);
              }
            });
        }); 0''')

    def test_03_webRequest_scripts(self):
        self.await_test1()
        self.check_cancel_and_redirect('script', 'js', 'addScript', '?q=test1')
        self.is_(self.in_page('message'), 'test1', 'good script ran')

    def test_04_webRequest_xhr_get(self):
        extension = self.expect({
            'file_script_xhr.js': {
                'type': 'script',
            },
            'xhr_resource': {
                'status': 404,
                'type': 'xmlhttprequest',
            },
        })
        self.in_page('addScript("file_script_xhr.js")')
        extension.await_message('done')
        extension.unload()

    def test_05_webRequest_nonexistent(self):
        extension = self.expect({
            'nonexistent_script_url.js': {
                'status': 404,
                'type': 'script',
            },
        })
        self.in_page('addScript("nonexistent_script_url.js")')
        extension.await_message('done')
        extension.unload()

    def test_06_webRequest_checkCached(self):
        page = self.open_tab(self.href)
        page.eval('''Promise.all(["file_image_good.png", "file_script_good.js?q=test1"].map(
            url => fetch(url).then(response => response.blob()))).then(() => 0)''')
        self.browser.close_target(page)

        extension = self.expect({
            'file_image_good.png': {
                'type': 'image',
                'cached': True,
            },
            'file_script_good.js': {
                'type': 'script',
                'cached': True,
            },
            'file_style_good.css': {
                'type': 'stylesheet',
                'cached': False,
            },
            'nonexistent_script_url.js': {
                'status': 404,
                'type': 'script',
                'cached': False,
            },
        })
        self.await_test1()

        self.in_page('addImage("file_image_good.png")')
        self.in_page('addScript("file_script_good.js?q=test1")')

        self.is_(self.in_page('message'), 'test1', 'good script ran')

        self.in_page('addStylesheet(`file_style_good.css?nocache=${Math.random()}`)')
        self.in_page('addScript("nonexistent_script_url.js")')
        extension.await_message('done')
        extension.unload()

    def test_07_webRequest_headers(self):
        extension = self.expect({
            'file_script_nonexistent.js': {
                'type': 'script',
                'status': 404,
                'headers': {
                    'request': {
                        'add': {
                            'X-WebRequest-request': 'text',
                            'X-WebRequest-request-binary': 'binary',
                        },
                        'modify': {
                            'user-agent': 'WebRequest',
                        },
                        'remove': [
                            'referer',
                        ],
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
                        'remove': [
                            'connection',
                        ],
                    },
                },
                'completion': 'onCompleted',
            },
        })
        self.in_page('addScript("file_script_nonexistent.js")')
        extension.await_message('done')
        # Port: what the server got.
        sent = {name.lower(): value for name, value in
                self.server.headers[f'{DIR}/file_script_nonexistent.js'].items()}
        self.is_(sent.get('x-webrequest-request'), 'text', 'the header that was added')
        self.is_(sent.get('user-agent'), 'WebRequest', 'the header that was changed')
        self.is_('referer' in sent, False, 'the header that was removed')
        extension.unload()

    def test_08_webRequest_tabId(self):
        tab_ext = self.load_extension(
            manifest={
                'permissions': [
                    'tabs',
                ],
            },
            background=JS(r'''function background() {
    let tab;
    browser.tabs.onCreated.addListener(newTab => {
      tab = newTab;
    });

    browser.test.onMessage.addListener(msg => {
      if (msg === "close-tab") {
        browser.tabs.remove(tab.id);
        browser.test.sendMessage("tab-closed");
      }
    });
  }'''))
        tab_ext.startup()

        extension = self.expect({
            'file_WebRequest_page3.html': {
                'type': 'main_frame',
            },
        })
        self.in_page('addLink(`file_WebRequest_page3.html?trigger=a&nocache=${Math.random()}`)'
                     '.click()')
        extension.await_message('done')

        tab_ext.send_message('close-tab')
        tab_ext.await_message('tab-closed')

        tab_ext.unload()
        extension.unload()

    def test_09_webRequest_tabId_browser(self):
        page_url = f'http://mochi.test:8888{DIR}/file_sample.html?nocache={random.random()}'
        tab_ext = self.load_extension(
            manifest={
                'permissions': [
                    'tabs',
                ],
            },
            background=JS(r'''async function background(url) {
    let tabId;
    browser.test.onMessage.addListener(async (msg) => {
      if (msg == "create") {
        let tab = await browser.tabs.create({url});
        tabId = tab.id;
        return;
      }
      if (msg == "done") {
        await browser.tabs.remove(tabId);
        browser.test.sendMessage("done");
      }
    });
    browser.test.sendMessage("origin", browser.runtime.getURL("/"));
  }''', json.dumps(page_url)))
        tab_ext.startup()
        tab_ext.await_message('origin')

        extension = make_extension(self)
        extension.startup()
        self.set_expected(extension, {
            'file_sample.html': {
                'type': 'main_frame',
            },
        })

        # open a tab from an extension principal
        tab_ext.send_message('create')
        extension.await_message('done')
        tab_ext.send_message('done')
        tab_ext.await_message('done')
        tab_ext.unload()
        extension.unload()

    def test_10_webRequest_frames(self):
        extension = self.expect({
            'redirection.sjs': {
                'status': 302,
                'type': 'sub_frame',
                'events': ['onBeforeRequest', 'onBeforeSendHeaders', 'onSendHeaders',
                           'onHeadersReceived', 'onBeforeRedirect'],
            },
            'dummy_page.html': {
                'type': 'sub_frame',
                'status': 404,
            },
            'badrobot': {
                'type': 'sub_frame',
                'status': 404,
                'events': ['onBeforeRequest', 'onBeforeSendHeaders', 'onSendHeaders',
                           'onErrorOccurred'],
                'error': 'NS_ERROR_UNKNOWN_HOST',
            },
        })
        self.in_page('addFrame("redirection.sjs")')
        self.in_page('addFrame("https://nonresolvablehostname.invalid/badrobot")')
        extension.await_message('done')
        extension.unload()

    def test_11_case_preserving(self):
        extension = self.load_extension(
            manifest={
                'permissions': [
                    'webRequest',
                    'webRequestBlocking',
                    'http://mochi.test/',
                ],
            },
            background=JS(r'''async function background() {
    // This is testing if header names preserve case,
    // so the case-sensitive comparison is on purpose.
    function ua({url, requestHeaders}) {
      if (url.endsWith("?blind-add")) {
        requestHeaders.push({name: "user-agent", value: "Blind/Add"});
        return {requestHeaders};
      }
      for (const header of requestHeaders) {
        if (header.name === "User-Agent") {
          header.value = "Case/Sensitive";
        }
      }
      return {requestHeaders};
    }

    await browser.webRequest.onBeforeSendHeaders.addListener(ua, {urls: ["<all_urls>"]}, ["blocking", "requestHeaders"]);
    browser.test.sendMessage("ready");
  }'''))
        extension.startup()
        extension.await_message('ready')

        def user_agent(url):
            return self.in_page(f'fetch("{url}").then(r => r.json()).then(h => h["user-agent"])')

        self.is_(user_agent('return_headers.sjs'), 'Case/Sensitive',
                 'User-Agent header matched and changed.')
        self.is_(user_agent('return_headers.sjs?blind-add'), 'Blind/Add',
                 'User-Agent header blindly added.')
        extension.unload()
