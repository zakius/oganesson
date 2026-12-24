"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_webrequest_background_events.html.

The add-ons' code is Firefox's, as it is. The test's page is a secure one for
the browser (--unsafely-treat-insecure-origin-as-secure), instead of Firefox's
pref dom.serviceWorkers.testing.enabled. https://example.com/example.txt lets
other sites read it: the network service ends a request that CORS refuses
before the add-on gets onResponseStarted, which Firefox sends."""

from extension_test_utils import JS
from firefox.head_mochitest import DIR, MochitestTest
from firefox.head_webrequest import WebRequestTest


class WebRequestBackgroundEventsTest(WebRequestTest):
    browser_args = (*MochitestTest.browser_args,
                    '--unsafely-treat-insecure-origin-as-secure=http://mochi.test:8888')
    routes = {
        '/example.txt': (404, {'Access-Control-Allow-Origin': '*'}, b''),
        f'{DIR}/webrequest_worker.js': (200, {'Content-Type': 'text/javascript'}, b'''"use strict";

fetch("https://example.com/example.txt");
'''),
    }

    def test_01_webRequest_serviceworker_events(self):
        extension = self.load_extension(
            manifest={
                'permissions': [
                    'webRequest',
                    '<all_urls>',
                ],
            },
            background=JS(r'''function background() {
      let eventNames = new Set([
        "onBeforeRequest",
        "onBeforeSendHeaders",
        "onSendHeaders",
        "onHeadersReceived",
        "onResponseStarted",
        "onCompleted",
        "onErrorOccurred",
      ]);

      function listener(name) {
        browser.test.assertTrue(eventNames.has(name), `received ${name}`);
        eventNames.delete(name);
        if (name == "onCompleted") {
          eventNames.delete("onErrorOccurred");
        } else if (name == "onErrorOccurred") {
          eventNames.delete("onCompleted");
        }
        if (eventNames.size == 0) {
          browser.test.sendMessage("done");
        }
      }

      for (let name of eventNames) {
        browser.webRequest[name].addListener(
          listener.bind(null, name),
          {urls: ["https://example.com/*"]}
        );
      }
    }'''))
        extension.startup()
        self.register_worker('webrequest_worker.js')
        extension.await_message('done')
        self.unregister_worker()
        extension.unload()

    def test_02_webRequest_background_events(self):
        extension = self.load_extension(
            manifest={
                'permissions': [
                    'webRequest',
                    '<all_urls>',
                ],
            },
            background=JS(r'''async function background() {
      let eventNames = new Set([
        "onBeforeRequest",
        "onBeforeSendHeaders",
        "onSendHeaders",
        "onHeadersReceived",
        "onResponseStarted",
        "onCompleted",
      ]);

      function listener(name, details) {
        browser.test.assertTrue(eventNames.has(name), `received ${name}`);
        eventNames.delete(name);

        if (eventNames.size === 0) {
          browser.test.assertEq("xmlhttprequest", details.type, "correct type for fetch [see bug 1366710]");
          browser.test.assertEq(0, eventNames.size, "messages received");
          browser.test.sendMessage("done");
        }
      }

      for (let name of eventNames) {
        browser.webRequest[name].addListener(
          listener.bind(null, name),
          {urls: ["https://example.com/*"]}
        );
      }

      // Round-trip through ext-webRequest.js implementation to ensure that the
      // listeners have been registered (workaround for bug 1300234).
      await browser.webRequest.handlerBehaviorChanged();

      fetch("https://example.com/example.txt").then(() => {
        browser.test.succeed("Fetch succeeded.");
      }, () => {
        browser.test.fail("fetch received");
        browser.test.sendMessage("done");
      });
    }'''))
        extension.startup()
        extension.await_message('done')
        extension.unload()
