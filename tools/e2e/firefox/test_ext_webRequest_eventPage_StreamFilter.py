"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_eventPage_StreamFilter.js.

Use a real event page timeout and its DevTools target ID. A call to
getBackgroundPage during suspension takes the place of Gecko's simulated
idle reset. Left out Gecko's reset-idle events, Glean counters and the two
listener-leak tasks that count ExtensionChild's internal listeners."""

import json
import threading
import time

from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest
from firefox.head_contentscript import DUMMY

FILTER = r'''async function (urlPath) {
      browser.webRequest.onBeforeRequest.addListener(
        request => {
          browser.test.log(`webRequest request intercepted: ${request.url}`);
          const filter = browser.webRequest.filterResponseData(
            request.requestId
          );
          const decoder = new TextDecoder("utf-8");
          const encoder = new TextEncoder();
          filter.onstart = () => {
            browser.test.sendMessage("streamfilter:started");
          };
          filter.ondata = event => {
            let str = decoder.decode(event.data, { stream: true });
            filter.write(encoder.encode(str));
          };
          filter.onstop = () => {
            filter.close();
            browser.test.sendMessage("streamfilter:stopped");
          };
        },
        {
          urls: [`http://example.com/${urlPath}`],
        },
        ["blocking"]
      );
      browser.test.sendMessage("bg:ready");
    }'''

SUSPEND = JS('''async function () {
      let interceptedRequestId;
      let resolvePendingWebRequest;

      browser.runtime.onSuspend.addListener(async () => {
        await browser.test.assertThrows(
          () => browser.webRequest.filterResponseData(interceptedRequestId),
          /forbidden while background extension global is suspending/,
          "Got the expected exception raised from filterResponseData calls while suspending"
        );
        browser.test.sendMessage("suspend-listener");
      });

      browser.runtime.onSuspendCanceled.addListener(async () => {
        // Once onSuspendCanceled is emitted, filterResponseData
        // is expected to don't throw.
        const filter =
          browser.webRequest.filterResponseData(interceptedRequestId);
        resolvePendingWebRequest();
        filter.onstop = () => {
          filter.disconnect();
          browser.test.sendMessage("suspend-canceled-listener");
        };
      });

      browser.webRequest.onBeforeRequest.addListener(
        request => {
          browser.test.log(`webRequest request intercepted: ${request.url}`);
          interceptedRequestId = request.requestId;
          return new Promise(resolve => {
            resolvePendingWebRequest = resolve;
            browser.test.sendMessage("webrequest-listener:done");
          });
        },
        {
          urls: [`http://example.com/completed_request`],
        },
        ["blocking"]
      );
      browser.test.sendMessage("bg:ready");
    }''')


class WebRequestEventPageStreamFilterTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)
    hosts = ('example.com',)
    routes = {'/': DUMMY, '/completed_request': (200, {}, b'somedata\n')}

    def start_request(self, version, background, path):
        permissions = ['webRequest', 'webRequestBlocking']
        if version == 3:
            permissions.append('webRequestFilterResponse')
        extension = self.load_extension(
            manifest={
                'manifest_version': version,
                'background': {} if version == 3 else {'persistent': False},
                'permissions': permissions,
                'host_permissions': ['http://example.com/*'],
            }, background=background)
        extension.startup()
        extension.await_message('bg:ready', timeout=10)
        page = self.open_tab('http://example.com/')
        self.addCleanup(self.browser.close_target, page)
        page.eval(f'window.done = fetch("/{path}").then(r => r.text()); true', gesture=False)
        return extension, page

    def idle(self, version, pending):
        stop = threading.Event()
        self.addCleanup(stop.set)

        def body():
            yield b'somedata\n'
            while not stop.wait(0.05):
                yield b'continue\n'

        self.server.routes['/pending_request'] = (200, {'Content-Length': '10000'}, body())
        path = 'pending_request' if pending else 'completed_request'
        extension, page = self.start_request(version, JS(FILTER, json.dumps(path)), path)
        extension.await_message('streamfilter:started', timeout=10)
        if pending:
            # Don't attach a debugger, which itself keeps the event page alive.
            target = next(t for t in self.browser.targets()
                          if t['type'] == 'background_page' and extension.id in t['url'])
            time.sleep(17)  # 10 s idle plus the 5 s suspend grace period.
            self.check(any(t['id'] == target['id'] for t in self.browser.targets()),
                       'An active StreamFilter should keep the original background alive')
        else:
            extension.await_message('streamfilter:stopped')
            extension.terminate_background()
        extension.unload()
        stop.set()
        if pending:
            page.eval("done.catch(e => { if (e.message !== 'Failed to fetch') throw e; })")
        else:
            page.eval('done')

    def test_active_mv2(self):
        self.idle(2, True)

    def test_active_mv3(self):
        self.idle(3, True)

    def test_inactive_mv2(self):
        self.idle(2, False)

    def test_inactive_mv3(self):
        self.idle(3, False)

    def suspend(self, version):
        extension, page = self.start_request(version, SUSPEND, 'completed_request')
        extension.await_message('webrequest-listener:done', timeout=10)
        extension.await_message('suspend-listener')
        extension.wakeup_background()
        extension.await_message('suspend-canceled-listener')
        extension.unload()

    def test_while_suspending_mv2(self):
        self.suspend(2)

    def test_while_suspending_mv3(self):
        self.suspend(3)
