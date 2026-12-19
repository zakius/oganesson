"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_suspend.js.

The add-ons' code is Firefox's, as it is. The test's own fetches run in a page
of example.com, which loads before the add-on does, so that its own requests
aren't among those the add-on sees. Firefox's test cancels the suspended
request with Gecko's channel.cancel(); here the page aborts its fetch, whose
answer the server holds back until then. Firefox reads the changed response
header in Gecko's onStartRequest; here the page reads it from its fetch's
response."""

import json
import threading

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

BASE_URL = 'http://example.com'
# Ends the wait of the server's answer that test_02 aborts.
ABORTED = threading.Event()


def return_headers(headers):
    values = {name.lower(): value for name, value in headers.items()}
    return 200, {'Content-Type': 'text/plain'}, json.dumps(values).encode()


def held_back(_headers):
    ABORTED.wait(30)
    return 200, {}, b'ok'


class WebRequestSuspendTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/': (200, {}, b'ok'),
        '/page': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html>ok'),
        '/return_headers.sjs': return_headers,
        '/dummy': held_back,
        '/visited': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html>ok'),
    }

    def load(self, background):
        return self.load_extension(
            manifest={'permissions': ['webRequest', 'webRequestBlocking', f'{BASE_URL}/']},
            background=background)

    def test_01_suspend(self):
        page = self.open_tab(f'{BASE_URL}/page')
        extension = self.load(
            background=JS(r'''function background() {
      browser.webRequest.onBeforeSendHeaders.addListener(
        () => {
          // Make sure that returning undefined or a promise that resolves to
          // undefined does not break later handlers.
        },
        { urls: ["<all_urls>"] },
        ["blocking", "requestHeaders"]
      );

      browser.webRequest.onBeforeSendHeaders.addListener(
        () => {
          return Promise.resolve();
        },
        { urls: ["<all_urls>"] },
        ["blocking", "requestHeaders"]
      );

      browser.webRequest.onBeforeSendHeaders.addListener(
        details => {
          let requestHeaders = details.requestHeaders.concat({
            name: "Foo",
            value: "Bar",
          });

          return new Promise(resolve => {
            // eslint-disable-next-line mozilla/no-arbitrary-setTimeout
            setTimeout(resolve, 500);
          }).then(() => {
            return { requestHeaders };
          });
        },
        { urls: ["<all_urls>"] },
        ["blocking", "requestHeaders"]
      );
    }'''))
        extension.startup()

        headers = json.loads(page.eval(
            f"fetch('{BASE_URL}/return_headers.sjs').then(response => response.text())"))
        self.is_(headers.get('foo'), 'Bar',
                 'Request header was correctly set on suspended request')
        extension.unload()

    def test_02_error_resume(self):
        # Requests that were cancelled while suspended for a blocking listener
        # are correctly resumed.
        page = self.open_tab(f'{BASE_URL}/page')
        extension = self.load(
            background=JS(r'''function background() {
      browser.webRequest.onBeforeSendHeaders.addListener(
        details => {
          browser.test.log(`onBeforeSendHeaders({url: ${details.url}})`);

          if (details.url === "http://example.com/dummy") {
            browser.test.sendMessage("got-before-send-headers");
          }
        },
        { urls: ["<all_urls>"] },
        ["blocking"]
      );

      browser.webRequest.onErrorOccurred.addListener(
        details => {
          browser.test.log(`onErrorOccurred({url: ${details.url}})`);

          if (details.url === "http://example.com/dummy") {
            browser.test.sendMessage("got-error-occurred");
          }
        },
        { urls: ["<all_urls>"] }
      );
    }'''))
        extension.startup()

        page.eval(f"""globalThis.controller = new AbortController();
            globalThis.fetched = fetch('{BASE_URL}/dummy', {{signal: controller.signal}})
                .then(() => 'ok', error => error.name); 0""")
        extension.await_message('got-before-send-headers')
        page.eval('controller.abort()')
        self.is_(page.eval('fetched'), 'AbortError', 'Got expected error.')
        ABORTED.set()
        extension.await_message('got-error-occurred')
        extension.unload()

    def test_03_set_responseHeaders(self):
        # Response header modifications take effect before the page gets the
        # response.
        page = self.open_tab(f'{BASE_URL}/page')
        extension = self.load(
            background=JS(r'''function background() {
      browser.webRequest.onHeadersReceived.addListener(
        details => {
          browser.test.log(`onHeadersReceived({url: ${details.url}})`);

          details.responseHeaders.push({ name: "foo", value: "bar" });

          return { responseHeaders: details.responseHeaders };
        },
        { urls: ["http://example.com/?modify_headers"] },
        ["blocking", "responseHeaders"]
      );
    }'''))
        extension.startup()

        header = page.eval(f"fetch('{BASE_URL}/?modify_headers')"
                           ".then(response => response.headers.get('foo'))")
        self.is_(header, 'bar', 'Expected Foo header value')
        extension.unload()

    def test_04_logged_error_on_promise_result(self):
        # Exceptions raised from a blocking webRequest listener that returns a
        # promise are logged as expected.
        extension = self.load(
            background=JS(r'''function background() {
      async function onBeforeRequest() {
        throw new Error("Expected webRequest exception from a promise result");
      }

      let exceptionRaised = false;

      browser.webRequest.onBeforeRequest.addListener(
        () => {
          if (exceptionRaised) {
            return;
          }

          // We only need to raise the exception once.
          exceptionRaised = true;
          return onBeforeRequest();
        },
        {
          urls: ["http://example.com/*"],
          types: ["main_frame"],
        },
        ["blocking"]
      );

      browser.webRequest.onBeforeRequest.addListener(
        () => {
          browser.test.sendMessage("web-request-event-received");
        },
        {
          urls: ["http://example.com/*"],
          types: ["main_frame"],
        },
        ["blocking"]
      );
    }'''))
        extension.startup()

        self.open_tab(f'{BASE_URL}/visited')
        extension.await_message('web-request-event-received')
        wait_for(lambda: any('Expected webRequest exception from a promise result' in line
                             for line in self.console_errors()),
                 what='the expected console message')
        extension.unload()
