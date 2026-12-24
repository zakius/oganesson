"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_cache_api.js.

The add-ons' code is Firefox's, but for the message of a failed request, which
is Chromium's. The port leaves out the cache's end on uninstall, which Firefox
reads with a CacheStorage of its own, and the error that only Firefox gives a
content script for Cache.put()."""

from extension_test_utils import JS, FirefoxTest

FIREFOX_ERROR = 'NetworkError when attempting to fetch resource.'
CHROMIUM_ERROR = 'Failed to fetch'

BACKGROUND = JS(r'''async function background() {
  try {
    const BASE_URL = `http://example.com/dummy`;

    const cache = await window.caches.open("test-cache-api");
    browser.test.assertTrue(
      await window.caches.has("test-cache-api"),
      "CacheStorage.has should resolve to true"
    );

    // Test that adding and requesting cached http urls
    // works as well.
    await cache.add(BASE_URL);
    browser.test.assertEq(
      "test_ext_cache_api.js",
      await cache.match(BASE_URL).then(res => res?.text()),
      "Got the expected content from the cached http url"
    );

    // Test that the http urls that the cache API is allowed
    // to fetch and cache are limited by the host permissions
    // associated to the extensions (same as when the extension
    // for fetch from those urls using fetch or XHR).
    await browser.test.assertRejects(
      cache.add(`http://anotherdomain.com/dummy`),
      "NetworkError when attempting to fetch resource.",
      "Got the expected rejection of requesting an http not allowed by host permissions"
    );

    // Test that deleting the cache storage works as expected.
    browser.test.assertTrue(
      await window.caches.delete("test-cache-api"),
      "Cache deleted successfully"
    );
    browser.test.assertTrue(
      !(await window.caches.has("test-cache-api")),
      "CacheStorage.has should resolve to false"
    );
  } catch (err) {
    browser.test.fail(`Unexpected error on using Cache API: ${err}`);
    throw err;
  } finally {
    browser.test.sendMessage("test-cache-api-allowed");
  }
}'''.replace(FIREFOX_ERROR, CHROMIUM_ERROR))

SHARED_WORKER_BACKGROUND = JS(r'''async function () {
  const BASE_URL_OK = `http://example.com/dummy`;
  const BASE_URL_KO = `http://anotherdomain.com/dummy`;
  const worker = new SharedWorker("worker.js");
  const { data: resultOK } = await new Promise(resolve => {
    worker.port.onmessage = resolve;
    worker.port.postMessage(["worker-cacheapi-test-allowed", BASE_URL_OK]);
  });
  browser.test.assertDeepEq(
    ["worker-cacheapi-test-allowed:result", { success: true }],
    resultOK,
    "Got success result from extension worker for allowed host url"
  );
  const { data: resultKO } = await new Promise(resolve => {
    worker.port.onmessage = resolve;
    worker.port.postMessage(["worker-cacheapi-test-disallowed", BASE_URL_KO]);
  });
  browser.test.assertDeepEq(
    [
      "worker-cacheapi-test-disallowed:result",
      { error: "NetworkError when attempting to fetch resource." },
    ],
    resultKO,
    "Got result from extension worker for disallowed host url"
  );

  browser.test.assertTrue(
    await window.caches.has("test-cache-api"),
    "CacheStorage.has should resolve to true"
  );
  const cache = await window.caches.open("test-cache-api");
  browser.test.assertEq(
    "test_ext_cache_api.js",
    await cache.match(BASE_URL_OK).then(res => res?.text()),
    "Got the expected content from the cached http url"
  );
  browser.test.assertEq(
    true,
    await cache.match(BASE_URL_KO).then(res => res == undefined),
    "Got no match for the http url that isn't allowed by host permissions"
  );

  browser.test.sendMessage("test-cacheapi-sharedworker:done");
}'''.replace(
    FIREFOX_ERROR, CHROMIUM_ERROR))

SHARED_WORKER = JS(r'''function () {
  self.onconnect = evt => {
    const port = evt.ports[0];
    port.onmessage = async evt => {
      let result = {};
      let message;
      try {
        const [msg, BASE_URL] = evt.data;
        message = msg;
        const cache = await self.caches.open("test-cache-api");
        await cache.add(BASE_URL);
        result.success = true;
      } catch (err) {
        result.error = err.message;
        throw err;
      } finally {
        port.postMessage([`${message}:result`, result]);
      }
    };
  };
}''')


class CacheApiTest(FirefoxTest):
    hosts = ('example.com', 'anotherdomain.com')
    routes = {'/dummy': (200, {'Content-Type': 'text/html'}, b'test_ext_cache_api.js')}

    def test_01_cache_api_http_resource_allowed(self):
        extension = self.load_extension(
            manifest={'permissions': ['http://example.com/*']},
            background=BACKGROUND)
        extension.startup()
        extension.await_message('test-cache-api-allowed')
        extension.unload()

    def test_02_cache_api_from_ext_shared_worker(self):
        extension = self.load_extension(
            background=SHARED_WORKER_BACKGROUND,
            manifest={'permissions': ['http://example.com/*']},
            files={
                'worker.js': SHARED_WORKER,
            })
        extension.startup()
        extension.await_message('test-cacheapi-sharedworker:done')
        extension.unload()
