"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_dnr_webrequest.js.

The add-ons' code is Firefox's but for one text: a refused fetch() has
Chromium's text, "Failed to fetch" (head_dnr.py). createHttpServer() is the
class's server (head_dnr.py). Firefox's /never_reached fails the test when it
is reached; here the test's end looks at the server's requests.

A blocking listener needs webRequestBlocking, which Chromium gives to no
Manifest V3 add-on, so the add-ons with one are Manifest V2 ones here. Rules
and listeners meet in the same way in both.

Left out: the second half of
redirect_with_webRequest_after_failing_dnr_redirect, a redirect to a URL that is
longer than Gecko takes (its pref network.standard-url.max-length).
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head_dnr


class DnrWebrequestTest(FirefoxTest):
    hosts = ('example.com', 'redir')
    routes = {
        '/': (200, {}, b''),
        '/source': (200, {'Access-Control-Allow-Origin': '*'}, b''),
        '/destination': (200, {'Access-Control-Allow-Origin': '*'}, b''),
    }

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        head_dnr.serve_every_method(cls.server)

    def tearDown(self):
        super().tearDown()
        self.assertNotIn('/never_reached', self.server.requests)

    def test_01_block_request_with_dnr(self):
        background = JS('''async function background() {
    let onBeforeRequestPromise = new Promise(resolve => {
      browser.webRequest.onBeforeRequest.addListener(resolve, {
        urls: ["*://example.com/*"],
      });
    });
    await browser.declarativeNetRequest.updateSessionRules({
      addRules: [
        {
          id: 1,
          condition: { requestDomains: ["example.com"] },
          action: { type: "block" },
        },
      ],
    });

    await browser.test.assertRejects(
      fetch("http://example.com/never_reached"),
      "Failed to fetch",
      "blocked by DNR rule"
    );
    // DNR is documented to take precedence over webRequest. We should still
    // receive the webRequest event, however.
    browser.test.log("Waiting for webRequest.onBeforeRequest...");
    await onBeforeRequestPromise;
    browser.test.log("Seen webRequest.onBeforeRequest!");

    browser.test.notifyPass();
  }''')
        extension = self.load_extension(
            allow_insecure_requests=True,
            background=background,
            manifest={
                'manifest_version': 3,
                'granted_host_permissions': True,
                'host_permissions': ['*://example.com/*'],
                'permissions': ['declarativeNetRequest', 'webRequest'],
            })
        extension.startup()
        extension.await_finish()
        extension.unload()

    def test_02_upgradeScheme_and_redirect_request_with_dnr(self):
        background = JS('''async function background() {
    let onBeforeRequestSeen = [];
    const redirected = Promise.withResolvers();
    browser.webRequest.onBeforeRequest.addListener(
      d => {
        onBeforeRequestSeen.push(d.url);
        if (d.url === "http://redir/here") {
          redirected.resolve();
        }
        // webRequest cancels, but DNR should actually be taking precedence.
        return { cancel: true };
      },
      { urls: ["*://example.com/*", "http://redir/here"] },
      ["blocking"]
    );
    await browser.declarativeNetRequest.updateSessionRules({
      addRules: [
        {
          id: 1,
          condition: { requestDomains: ["example.com"] },
          action: { type: "upgradeScheme" },
        },
        {
          id: 2,
          condition: { requestDomains: ["example.com"], urlFilter: "|https:*" },
          action: { type: "redirect", redirect: { url: "http://redir/here" } },
          // The upgradeScheme and redirect actions have equal precedence. To
          // make sure that the redirect action is executed when both rules
          // match, we assign a higher priority to the redirect action.
          priority: 2,
        },
      ],
    });

    await browser.test.assertRejects(
      fetch("http://example.com/never_reached"),
      "Failed to fetch",
      "although initially redirected by DNR, ultimately blocked by webRequest"
    );
    // The browser can report the failed fetch before the last event reaches
    // this background page. Check the sequence once both have arrived.
    await redirected.promise;
    // DNR is documented to take precedence over webRequest.
    // So we should actually see redirects according to the DNR rules, and
    // the webRequest listener should still be able to observe all requests.
    browser.test.assertDeepEq(
      [
        "http://example.com/never_reached",
        "https://example.com/never_reached",
        "http://redir/here",
      ],
      onBeforeRequestSeen,
      "Expected onBeforeRequest events"
    );

    browser.test.notifyPass();
  }''')
        extension = self.load_extension(
            background=background,
            manifest={
                'manifest_version': 2,
                'permissions': ['declarativeNetRequest', 'webRequest', 'webRequestBlocking',
                                '*://example.com/*', '*://redir/*'],
            })
        extension.startup()
        extension.await_finish()
        extension.unload()

    def test_03_block_request_with_webRequest_after_allow_with_dnr(self):
        background = JS('''async function background() {
    let onBeforeRequestSeen = [];
    browser.webRequest.onBeforeRequest.addListener(
      d => {
        onBeforeRequestSeen.push(d.url);
        return { cancel: !d.url.includes("webRequestNoCancel") };
      },
      { urls: ["*://example.com/*"] },
      ["blocking"]
    );
    // All DNR actions that do not end up canceling/redirecting the request:
    await browser.declarativeNetRequest.updateSessionRules({
      addRules: [
        {
          id: 1,
          condition: { requestMethods: ["get"] },
          action: { type: "allow" },
        },
        {
          id: 2,
          condition: { requestMethods: ["put"] },
          action: {
            type: "modifyHeaders",
            requestHeaders: [{ operation: "set", header: "x", value: "y" }],
          },
        },
      ],
    });

    await browser.test.assertRejects(
      fetch("http://example.com/never_reached?1", { method: "get" }),
      "Failed to fetch",
      "despite DNR 'allow' rule, still blocked by webRequest"
    );
    await browser.test.assertRejects(
      fetch("http://example.com/never_reached?2", { method: "put" }),
      "Failed to fetch",
      "despite DNR 'modifyHeaders' rule, still blocked by webRequest"
    );
    // Just to rule out the request having been canceled by DNR instead of
    // webRequest, repeat the requests and verify that they succeed.
    await fetch("http://example.com/?webRequestNoCancel1", { method: "get" });
    await fetch("http://example.com/?webRequestNoCancel2", { method: "put" });

    browser.test.assertDeepEq(
      [
        "http://example.com/never_reached?1",
        "http://example.com/never_reached?2",
        "http://example.com/?webRequestNoCancel1",
        "http://example.com/?webRequestNoCancel2",
      ],
      onBeforeRequestSeen,
      "Expected onBeforeRequest events"
    );

    browser.test.notifyPass();
  }''')
        extension = self.load_extension(
            background=background,
            manifest={
                'manifest_version': 2,
                'permissions': ['declarativeNetRequest', 'webRequest', 'webRequestBlocking',
                                '*://example.com/*'],
            })
        extension.startup()
        extension.await_finish()
        extension.unload()

    def test_04_redirect_with_webRequest_after_failing_dnr_redirect(self):
        background = JS('''async function background() {
    browser.webRequest.onBeforeRequest.addListener(
      () => {
        return { redirectUrl: "http://redir/destination?by-webrequest" };
      },
      { urls: ["*://example.com/*"] },
      ["blocking"]
    );
    await browser.declarativeNetRequest.updateSessionRules({
      addRules: [
        {
          id: 1,
          condition: { requestDomains: ["example.com"] },
          action: {
            type: "redirect",
            redirect: {
              transform: {
                host: "redir",
                path: "/destination",
                queryTransform: {
                  addOrReplaceParams: [
                    { key: "dnr", value: "x", replaceOnly: true },
                  ],
                },
              },
            },
          },
        },
      ],
    });

    browser.test.assertEq(
      "http://redir/destination?1",
      (await fetch("http://example.com/never_reached?1")).url,
      "Successful DNR redirect."
    );

    browser.test.notifyPass();
  }''')
        extension = self.load_extension(
            background=background,
            manifest={
                'manifest_version': 2,
                'permissions': ['declarativeNetRequest', 'webRequest', 'webRequestBlocking',
                                '*://example.com/*'],
            })
        extension.startup()
        extension.await_finish()
        extension.unload()
