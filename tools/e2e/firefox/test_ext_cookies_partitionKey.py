"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_cookies_partitionKey.js.

The add-ons' code is Firefox's, as it is. Firefox's prefs, in this browser's
form:

- network.cookie.sameSite.noneRequiresSecure off: the content setting
  legacy_cookie_access, allowed for every site. With it, Chromium takes a
  SameSite=None cookie that isn't Secure, and sends a cookie without SameSite
  to every site's frames, as Firefox does.
- network.cookie.cookieBehavior 4, no partitioning: the setting that allows
  third-party cookies, which this browser blocks by default.
- network.cookie.cookieBehavior 5 (dFPI), which partitions every cookie of a
  frame of another site: this browser partitions only a cookie that asks for it
  (CHIPS). So in these tasks the frame's cookies are "Secure; Partitioned", and
  its host counts as secure (--unsafely-treat-insecure-origin-as-secure).
  Firefox's test turns CHIPS off (optInPartitioning) only because its server has
  no HTTPS.
- privacy.firstparty.isolate and privacy.dynamic_firstparty.use_site off have
  no equal in this browser: their tasks run without them.

Each test that fails would leave its cookies to the next one's checks. So the
cookies go after each test, and the last one, which checks in Firefox that the
tasks left none, checks it for every test."""

import json

from extension_test_utils import JS, FirefoxTest

FIRST_DOMAIN = 'first.example.com'
FIRST_DOMAIN_ETLD_PLUS_1 = 'example.com'
FIRST_DOMAIN_ETLD_PLUS_MANY = 'nested.under.first.example.com'
THIRD_PARTY_DOMAIN = 'third.example.net'

HTML = {'Content-Type': 'text/html; charset=utf-8'}


def framed(attributes=''):
    return (200, {**HTML, 'Set-Cookie': [f'delete_me=frame; SameSite=none{attributes}',
                                         f'edit_me=frame; SameSite=none{attributes}']}, b'')


FRAMED = framed()
FRAMED_PARTITIONED = framed('; Secure; Partitioned')

ROUTES = {
    '/top': (200, {**HTML, 'Set-Cookie': ['delete_me=top; SameSite=none',
                                          'edit_me=top; SameSite=none']},
             b'<!DOCTYPE html><iframe src="//third.example.net/framed"></iframe>'),
    '/framed': FRAMED,
}

# Background script of the extension that drives the test.
# It first waits for the content scripts in /top and /framed to connect,
# in order to verify that cookie operations by the extension API are reflected
# to the web page (verified through document.cookie from the content script).
DRIVER = JS(r'''function backgroundScript() {
  let portsByDomain = new Map();

  async function getDocumentCookies(port) {
    return new Promise(resolve => {
      port.onMessage.addListener(function listener(cookieString) {
        port.onMessage.removeListener(listener);
        resolve(cookieString);
      });
      port.postMessage("get_cookies");
    });
  }

  // Stringify cookie identifier for comparisons in assertions.
  function stringifyCookie(cookie) {
    if (!cookie) {
      return "COOKIE MISSING";
    }
    let domain = cookie.domain;
    if (!domain) {
      // The return value of `cookies.remove` has a URL instead of a domain.
      domain = new URL(cookie.url).hostname;
    }
    return `${cookie.name} domain=${domain} firstPartyDomain=${
      cookie.firstPartyDomain
    } partitionKey=${JSON.stringify(cookie.partitionKey)}`;
  }
  function stringifyCookies(cookies) {
    return cookies.map(stringifyCookie).sort().join(" , ");
  }

  // detailsIn may have partitionKey and firstPartyDomain attributes.
  // expectedOut has partitionKey and firstPartyDomain attributes.
  async function runTestCase({ domain, detailsIn, expectedOut }) {
    const port = portsByDomain.get(domain);
    browser.test.assertTrue(port, `Got port to document for ${domain}`);

    let allCookies = await browser.cookies.getAll({
      domain,
      firstPartyDomain: null,
      partitionKey: {},
    });

    let allCookiesWithFPD = await browser.cookies.getAll({
      domain,
      ...detailsIn,
    });
    browser.test.assertEq(
      stringifyCookies(allCookies),
      stringifyCookies(allCookiesWithFPD),
      "cookies.getAll returns consistent results"
    );

    for (let [key, expectedValue] of Object.entries(expectedOut)) {
      expectedValue = JSON.stringify(expectedValue);
      browser.test.assertTrue(
        allCookies.every(c => JSON.stringify(c[key]) === expectedValue),
        `All ${allCookies.length} cookies have ${key}=${expectedValue}`
      );
    }

    // delete_me: get, remove, get.
    const cookieToDelete = {
      url: `http://${domain}/`,
      name: "delete_me",
      ...detailsIn,
    };
    const deletedCookie = {
      ...cookieToDelete,
      ...expectedOut,
    };
    browser.test.assertEq(
      stringifyCookie(deletedCookie),
      stringifyCookie(await browser.cookies.get(cookieToDelete)),
      "delete_me cookie exists before removal"
    );
    browser.test.assertEq(
      stringifyCookie(deletedCookie),
      stringifyCookie(await browser.cookies.remove(cookieToDelete)),
      "delete_me cookie has been removed by cookies.remove"
    );
    browser.test.assertEq(
      null,
      await browser.cookies.get(cookieToDelete),
      "delete_me cookie does not exist any more"
    );

    // edit_me: set, retrieve via document.cookie
    const cookieToEdit = {
      url: `http://${domain}/`,
      name: "edit_me",
      ...detailsIn,
    };
    const editedCookie = await browser.cookies.set({
      ...cookieToEdit,
      value: `new_value_${domain}`,
    });
    browser.test.assertEq(
      stringifyCookie({ ...cookieToEdit, ...expectedOut }),
      stringifyCookie(editedCookie),
      "edit_me cookie updated"
    );
    browser.test.assertEq(
      await getDocumentCookies(port),
      `edit_me=new_value_${domain}`,
      "Expected cookies after removing and editing a cookie"
    );

    // edit_me: get, remove, getAll.
    browser.test.assertEq(
      stringifyCookie(editedCookie),
      stringifyCookie(await browser.cookies.get(cookieToEdit)),
      "edit_me cookie still exists"
    );
    await browser.cookies.remove(cookieToEdit);
    let allCookiesAtEnd = await browser.cookies.getAll({
      domain,
      firstPartyDomain: null,
      partitionKey: {},
    });
    browser.test.assertEq(
      "[]",
      JSON.stringify(allCookiesAtEnd),
      "No cookies left"
    );
  }

  let resolveTestReady;
  let testReadyPromise = new Promise(resolve => {
    resolveTestReady = resolve;
  });

  browser.test.onMessage.addListener(async (msg, testCase) => {
    await testReadyPromise;
    browser.test.assertEq("runTest", msg, `Starting: ${testCase.description}`);
    try {
      await runTestCase(testCase);
    } catch (e) {
      browser.test.fail(`Unexpected error: ${e} :: ${e.stack}`);
    }
    browser.test.sendMessage("runTest_done");
  });

  // cookie-checker-contentscript.js will connect.
  browser.runtime.onConnect.addListener(port => {
    portsByDomain.set(port.name, port);
    browser.test.log(`Got port #${portsByDomain.size} ${port.name}`);
    if (portsByDomain.size === 2) {
      // The top document and the embedded frame has loaded and the
      // content script that we use to read cookies is connected.
      // The test can now start.
      resolveTestReady();
    }
  });
}''')

CONTENT_SCRIPT = JS(r'''() => {
  const port = browser.runtime.connect({ name: location.hostname });
  port.onMessage.addListener(msg => {
    browser.test.assertEq(msg, "get_cookies", "Expected port message");
    port.postMessage(document.cookie);
  });
}''')

INVALID_PARTITION_KEY = JS(r'''async function background() {
  const url = "http://example.com/";
  const name = "dfpi_invalid_partitionKey_dummy_name";
  const value = "1";

  // Shorthands to minimize boilerplate.
  const set = d => browser.cookies.set({ url, name, value, ...d });
  const remove = d => browser.cookies.remove({ url, name, ...d });
  const get = d => browser.cookies.get({ url, name, ...d });
  const getAll = d => browser.cookies.getAll(d);

  await browser.test.assertRejects(
    set({ partitionKey: { topLevelSite: "example.net" } }),
    /Invalid value for 'partitionKey' attribute/,
    "partitionKey must be a URL, not a domain"
  );
  await browser.test.assertRejects(
    set({ partitionKey: { topLevelSite: "chrome://foo" } }),
    /Invalid value for 'partitionKey' attribute/,
    "partitionKey cannot be the chrome:-scheme (canonicalization fails)"
  );
  await browser.test.assertRejects(
    set({ partitionKey: { topLevelSite: "chrome://foo/foo/foo" } }),
    /Invalid value for 'partitionKey' attribute/,
    "partitionKey cannot be the chrome:-scheme (canonicalization passes)"
  );
  await browser.test.assertRejects(
    set({ partitionKey: { topLevelSite: "http://[]:" } }),
    /Invalid value for 'partitionKey' attribute/,
    "partitionKey must be a valid URL"
  );

  browser.test.assertThrows(
    () => get({ partitionKey: "" }),
    /Error processing partitionKey: Expected object instead of ""/,
    "cookies.get should reject invalid partitionKey (string)"
  );
  browser.test.assertThrows(
    () => get({ partitionKey: { topLevelSite: "http://x", badkey: 0 } }),
    /Error processing partitionKey: Unexpected property "badkey"/,
    "cookies.get should reject unsupported keys in partitionKey"
  );
  await browser.test.assertRejects(
    remove({ partitionKey: { topLevelSite: "invalid" } }),
    /Invalid value for 'partitionKey' attribute/,
    "cookies.remove should reject invalid partitionKey.topLevelSite"
  );
  await browser.test.assertRejects(
    get({ partitionKey: { topLevelSite: "invalid" } }),
    /Invalid value for 'partitionKey' attribute/,
    "cookies.get should reject invalid partitionKey.topLevelSite"
  );
  await browser.test.assertRejects(
    getAll({ partitionKey: { topLevelSite: "invalid" } }),
    /Invalid value for 'partitionKey' attribute/,
    "cookies.getAll should reject invalid partitionKey.topLevelSite"
  );

  // firstPartyDomain and partitionKey are mutually exclusive, because
  // FPI and dFPI are mutually exclusive.
  await browser.test.assertRejects(
    set({ firstPartyDomain: "example.net", partitionKey: {} }),
    /Partitioned cookies cannot have a 'firstPartyDomain' attribute./,
    "partitionKey and firstPartyDomain cannot both be non-empty"
  );

  // On Nightly, dFPI is enabled by default. We have to disable it first,
  // before we can enable FPI. Otherwise we would get error:
  // Can't enable firstPartyIsolate when cookieBehavior is 'partition_foreign'
  await browser.privacy.websites.cookieConfig.set({
    value: { behavior: "reject_trackers" },
  });
  await browser.privacy.websites.firstPartyIsolate.set({
    value: true,
  });

  // FPI and dFPI are mutually exclusive. FPI is documented to require the
  // firstPartyDomain attribute, let's verify that, despite it being
  // technically possible to support both attributes.
  for (let cookiesMethod of [get, getAll, remove, set]) {
    await browser.test.assertRejects(
      cookiesMethod({ partitionKey: { topLevelSite: url } }),
      /First-Party Isolation is enabled, but the required 'firstPartyDomain' attribute was not set./,
      `cookies.${cookiesMethod.name} requires firstPartyDomain when FPI is enabled`
    );
  }

  // The pref changes above (to dFPI/FPI) via the browser.privacy API  will
  // be undone when the extension unloads.

  browser.test.sendMessage("test_done");
}''')

MOZ_EXTENSION = JS(r'''async function background() {
  let cookie = await browser.cookies.set({
    url: "http://example.com/",
    name: "moz_ext_party",
    value: "1",
    // moz-extension: URL is passed here, in an attempt to mark the cookie
    // as part of the "moz-extension:"-partition. Below we will expect ""
    // because the dFPI implementation treats "moz-extension" as
    // unpartitioned, see
    // https://searchfox.org/mozilla-central/rev/ac7da6c7306d86e2f86a302ce1e170ad54b3c1fe/caps/OriginAttributes.cpp#79-82
    partitionKey: { topLevelSite: browser.runtime.getURL("/") },
  });
  browser.test.assertEq(
    null,
    cookie.partitionKey,
    "Cookies in moz-extension:-URL are unpartitioned"
  );
  let deletedCookie = await browser.cookies.remove({
    url: "http://example.com/",
    name: "moz_ext_party",
    partitionKey: { topLevelSite: "moz-extension://ignoreme" },
  });
  browser.test.assertEq(
    null,
    deletedCookie.partitionKey,
    "moz-extension:-partition key is treated as unpartitioned"
  );
  browser.test.sendMessage("test_done");
}''')

ABOUT_SCHEME = JS(r'''async function background() {
  let cookie = await browser.cookies.set({
    url: "http://example.com/",
    name: "moz_ext_party",
    value: "1",
    partitionKey: { topLevelSite: "about:blank" },
  });
  // It doesn't really make sense to partition in `about:blank` (since it
  // cannot really be a first party), but for completeness of test coverage
  // we also check that the use of an about:-scheme results in predictable
  // behavior. The weird "about://"-URL below is the serialization of the
  // internal value of the partitionKey attribute:
  // https://searchfox.org/mozilla-central/rev/ac7da6c7306d86e2f86a302ce1e170ad54b3c1fe/caps/OriginAttributes.cpp#73-77
  browser.test.assertEq(
    "about://about.ef2a7dd5-93bc-417f-a698-142c3116864f.mozilla",
    cookie.partitionKey.topLevelSite,
    "An URL-like representation of the internal about:-format is returned"
  );
  let deletedCookie = await browser.cookies.remove({
    url: "http://example.com/",
    name: "moz_ext_party",
    partitionKey: {
      topLevelSite:
        "about://about.ef2a7dd5-93bc-417f-a698-142c3116864f.mozilla",
    },
  });
  browser.test.assertEq(
    "about://about.ef2a7dd5-93bc-417f-a698-142c3116864f.mozilla",
    deletedCookie.partitionKey.topLevelSite,
    "Cookie can be deleted via the dummy about:-scheme"
  );
  browser.test.sendMessage("test_done");
}''')

SAME_SITE = JS(r'''async function background() {
  // Retrieve all cookies, partitioned and unpartitioned. We expect only
  // unpartitioned cookies at first because the top frame and the child
  // frame have the same origin.
  let initialCookies = await browser.cookies.getAll({ partitionKey: {} });
  browser.test.assertEq(
    "delete_me=frame,edit_me=frame",
    initialCookies.map(c => `${c.name}=${c.value}`).join(),
    "Same-site frames are in unpartitioned storage; /frame overwrites /top"
  );
  browser.test.assertTrue(
    await browser.cookies.remove({
      url: "https://third.example.net/",
      name: "delete_me",
    }),
    "Removed unpartitioned cookie"
  );
  browser.test.assertEq(
    "[null,null]",
    JSON.stringify(initialCookies.map(c => c.partitionKey)),
    "Cookies in same-site/same-origin frames are not partitioned"
  );

  // We only have one unpartitioned cookie (edit_cookie) left.

  // Add new cookie whose partitionKey is same-site relative to url.
  let newCookie = await browser.cookies.set({
    url: "http://third.example.net/",
    name: "edit_me",
    value: "url_is_partitionKey_eTLD+2",
    partitionKey: { topLevelSite: "http://third.example.net" },
  });
  browser.test.assertEq(
    "http://example.net",
    newCookie.partitionKey.topLevelSite,
    "Created cookie with partitionKey=url; eTLD+2 is normalized as eTLD+1"
  );

  browser.test.assertTrue(
    await browser.cookies.remove({
      url: "http://third.example.net/",
      name: "edit_me",
      partitionKey: {},
    }),
    "Removed unpartitioned cookie when partitionKey: {} is used"
  );

  browser.test.assertEq(
    null,
    await browser.cookies.remove({
      url: "http://third.example.net/",
      name: "edit_me",
      partitionKey: {},
    }),
    "No more unpartitioned cookies to remove"
  );

  browser.test.assertTrue(
    await browser.cookies.remove({
      url: "http://third.example.net/",
      name: "edit_me",
      partitionKey: { topLevelSite: "http://example.net" },
    }),
    "Removed partitioned cookie when partitionKey is passed"
  );

  browser.test.sendMessage("test_done");
}''')

GET_ALL = JS(r'''async function background() {
  const url = "http://third.example.net";
  const name = "test_url_is_identical_to_partitionKey";
  const partitionKey = { topLevelSite: "http://example.com" };
  const firstPartyDomain = "example.net";

  // Create non-partitioned cookie, create partitioned cookie.
  await browser.cookies.set({ url, name, value: "no_partition" });
  await browser.cookies.set({ url, name, value: "fpd", firstPartyDomain });
  await browser.cookies.set({ url, name, partitionKey, value: "party" });
  // partitionKey + firstPartyDomain was tested in dfpi_invalid_partitionKey

  async function getAllValues(details) {
    let cookies = await browser.cookies.getAll(details);
    let values = cookies.map(c => c.value);
    return values.sort().join(); // Serialize for use with assertEq.
  }

  browser.test.assertEq(
    "no_partition",
    await getAllValues({}),
    "getAll() returns unpartitioned by default"
  );

  browser.test.assertEq(
    "no_partition,party",
    await getAllValues({ partitionKey: {} }),
    "getAll() with partitionKey: {} returns all cookies"
  );

  browser.test.assertEq(
    "party",
    await getAllValues({ partitionKey }),
    "getAll() with specific partitionKey returns partitionKey cookies only"
  );

  browser.test.assertEq(
    "",
    await getAllValues({ partitionKey: { topLevelSite: url } }),
    "getAll() with partitionKey set to cookie URL does not match anything"
  );

  browser.test.assertEq(
    "",
    await getAllValues({ partitionKey, firstPartyDomain }),
    "getAll() with non-empty partitionKey and firstPartyDomain does not match anything"
  );
  browser.test.assertEq(
    "fpd",
    await getAllValues({ partitionKey: {}, firstPartyDomain }),
    "getAll() with empty partitionKey and firstPartyDomain matches fpd"
  );

  browser.test.assertEq(
    "fpd,no_partition,party",
    await getAllValues({ partitionKey: {}, firstPartyDomain: null }),
    "getAll() with empty partitionKey and firstPartyDomain:null matches everything"
  );

  await browser.cookies.remove({ url, name });
  await browser.cookies.remove({ url, name, firstPartyDomain });
  await browser.cookies.remove({ url, name, partitionKey });

  browser.test.sendMessage("test_done");
}''')

HAS_CROSS_SITE_ANCESTOR = JS(r'''async function background() {
  async function getAllValues(details) {
    let cookies = await browser.cookies.getAll(details);
    let values = cookies.map(c => c.value);
    return values.sort().join(); // Serialize for use with assertEq.
  }
  const urls = ["http://first.example.com", "http://third.example.net"];
  const name = "test_getAll_partitionKey_hasCrossSiteAncestor";
  const partitionKeyUnspecified = { topLevelSite: "http://example.com" };
  const partitionKeySameSite = {
    topLevelSite: "http://example.com",
    hasCrossSiteAncestor: false,
  };
  const partitionKeyForeign = {
    topLevelSite: "http://example.com",
    hasCrossSiteAncestor: true,
  };
  try {
    for (let url of urls) {
      await browser.cookies.set({ url, name, value: "no_partition" });
      if (url == "http://first.example.com") {
        await browser.cookies.set({
          url,
          name,
          value: "partition1",
          partitionKey: partitionKeySameSite,
        });
      } else {
        await browser.test.assertRejects(
          browser.cookies.set({
            url,
            name,
            value: "partition1",
            partitionKey: partitionKeySameSite,
          }),
          /Invalid value for 'partitionKey' attribute/,
          // When topLevelSite and url are cross-site, hasCrossSiteAncestor cannot be false
          "cookies.get should reject invalid partitionKey.topLevelSite"
        );
      }
      await browser.cookies.set({
        url,
        name,
        value: "partition3",
        partitionKey: partitionKeyForeign,
      });
      let cookie = await browser.cookies.set({
        url,
        name,
        value: "partitionX",
        partitionKey: partitionKeyUnspecified,
      });

      if (url == "http://first.example.com") {
        browser.test.assertDeepEq(
          partitionKeySameSite,
          cookie.partitionKey,
          "partitionKey.hasCrossSiteAncestor computed as false"
        );
        browser.test.assertEq(
          "no_partition,partition3,partitionX",
          await getAllValues({ partitionKey: {} }),
          "getAll() with empty partitionKey gets all cookies"
        );
        browser.test.assertEq(
          "partition3,partitionX",
          await getAllValues({ partitionKey: partitionKeyUnspecified }),
          "getAll() with partitionKey with undefined hasCrossSiteAncestor gets all partitioned cookies"
        );
        browser.test.assertEq(
          "partitionX",
          await getAllValues({ partitionKey: partitionKeySameSite }),
          "getAll() with partitionKey with false hasCrossSiteAncestor gets cookie stored with undefined hasCrossSiteAncestor"
        );
        browser.test.assertEq(
          "partition3",
          await getAllValues({ partitionKey: partitionKeyForeign }),
          "getAll() with partitionKey with true hasCrossSiteAncestor gets only cookie stored with true hasCrossSiteAncestor"
        );
      } else {
        browser.test.assertDeepEq(
          partitionKeyForeign,
          cookie.partitionKey,
          "partitionKey.hasCrossSiteAncestor computed as true"
        );
        browser.test.assertEq(
          "no_partition,partitionX",
          await getAllValues({ partitionKey: {} }),
          "getAll() with empty partitionKey gets all cookies"
        );
        browser.test.assertEq(
          "partitionX",
          await getAllValues({ partitionKey: partitionKeyUnspecified }),
          "getAll() with partitionKey with undefined hasCrossSiteAncestor gets all partitioned cookies"
        );
        browser.test.assertEq(
          "",
          await getAllValues({ partitionKey: partitionKeySameSite }),
          "getAll() with partitionKey with false hasCrossSiteAncestor gets no cookies"
        );
        browser.test.assertEq(
          "partitionX",
          await getAllValues({ partitionKey: partitionKeyForeign }),
          "getAll() with partitionKey with true hasCrossSiteAncestor gets cookie stored with undefined hasCrossSiteAncestor"
        );
      }

      let removedCookie = await browser.cookies.remove({ url, name });
      browser.test.assertTrue(
        removedCookie,
        "remove() without partitionKey removes unpartitioned cookie"
      );
      removedCookie = await browser.cookies.remove({ url, name });
      browser.test.assertDeepEq(
        null,
        removedCookie,
        "remove() without partitionKey does not remove partitioned cookies"
      );
      removedCookie = await browser.cookies.remove({
        url,
        name,
        partitionKey: partitionKeyUnspecified,
      });
      browser.test.assertTrue(
        removedCookie,
        "remove() with partitionKey and unspecified ancestry bit removes the cookie set with that parameter"
      );
      if (url == "http://first.example.com") {
        browser.test.assertDeepEq(
          partitionKeySameSite,
          removedCookie?.partitionKey,
          "remove() with partitionKey and unspecified ancestry bit removes the correct partitioned cookie"
        );
        removedCookie = await browser.cookies.remove({
          url,
          name,
          partitionKey: partitionKeySameSite,
        });
        browser.test.assertDeepEq(
          null,
          removedCookie,
          "remove() with same site partition key is the same as the unspecified ancentry for this url"
        );
        removedCookie = await browser.cookies.remove({
          url,
          name,
          partitionKey: partitionKeyForeign,
        });
        browser.test.assertTrue(
          removedCookie,
          "remove() with partitionKey and foreign ancestry bit removes the right cookie"
        );
      } else {
        browser.test.assertDeepEq(
          partitionKeyForeign,
          removedCookie?.partitionKey,
          "remove() with partitionKey and unspecified ancestry bit removes the correct partitioned cookie"
        );
        await browser.test.assertRejects(
          browser.cookies.remove({
            url,
            name,
            partitionKey: partitionKeySameSite,
          }),
          /Invalid value for 'partitionKey' attribute/,
          // When topLevelSite and url are cross-site, hasCrossSiteAncestor cannot be false
          "cookies.get should reject invalid partitionKey.topLevelSite"
        );
        removedCookie = await browser.cookies.remove({
          url,
          name,
          partitionKey: partitionKeyForeign,
        });
        browser.test.assertDeepEq(
          null,
          removedCookie,
          "remove() with foreign partition key is the same as the unspecified ancentry for this url"
        );
      }
    }
  } catch (e) {
    browser.test.fail("Unexpected error: " + e);
  }

  browser.test.sendMessage("test_done");
}''')

UNPARTITIONED = {'firstPartyDomain': '', 'partitionKey': None}


def partitioned(top_level_site):
    return {'firstPartyDomain': '',
            'partitionKey': {'topLevelSite': top_level_site, 'hasCrossSiteAncestor': True}}


class CookiesPartitionKeyTest(FirefoxTest):
    hosts = (FIRST_DOMAIN, FIRST_DOMAIN_ETLD_PLUS_MANY, THIRD_PARTY_DOMAIN)
    routes = dict(ROUTES)
    prefs = {'profile': {'cookie_controls_mode': 0,
                         'default_content_setting_values': {'legacy_cookie_access': 1}}}  # Allow.
    browser_args = (*FirefoxTest.browser_args,
                    f'--unsafely-treat-insecure-origin-as-secure=http://{THIRD_PARTY_DOMAIN}')
    # The cookies that each test left.
    left = []

    def setUp(self):
        super().setUp()
        self.routes['/framed'] = FRAMED
        # After tearDown(), which unloads a failed test's add-on.
        self.addCleanup(self.clear_cookies)

    def clear_cookies(self):
        for cookie in self.browser.browser_call('Storage.getCookies')['cookies']:
            self.left.append({'test': self._testMethodName, 'name': cookie['name'],
                              'value': cookie['value'], 'host': cookie['domain'],
                              'partitionKey': cookie.get('partitionKey')})
        self.browser.browser_call('Storage.clearCookies')

    def check_cookies_api(self, test_cases, top_domain=FIRST_DOMAIN):
        """testCookiesAPI(): the primary purpose of this test is to verify that
        the cookies API can read and write cookies that are actually in use by
        the web page."""
        # Match patterns without the port, as in Firefox's test.
        top_host = top_domain.split(':')[0]
        extension = self.load_extension(
            background=DRIVER,
            manifest={
                'permissions': ['cookies', f'*://{top_host}/*', f'*://{THIRD_PARTY_DOMAIN}/*'],
                'content_scripts': [{
                    'js': ['cookie-checker-contentscript.js'],
                    'matches': [f'*://{top_host}/top', f'*://{THIRD_PARTY_DOMAIN}/framed'],
                    'all_frames': True,
                    'run_at': 'document_end',
                }],
            },
            files={'cookie-checker-contentscript.js': CONTENT_SCRIPT})
        extension.startup()
        page = self.open_tab(f'http://{top_domain}/top')
        for test_case in test_cases:
            extension.send_message('runTest', test_case)
            extension.await_message('runTest_done')
        self.browser.close_target(page)
        extension.unload()

    def run_background(self, background, permissions, **kwargs):
        extension = self.load_extension(background=background,
                                        manifest={'permissions': permissions}, **kwargs)
        extension.startup()
        extension.await_message('test_done')
        extension.unload()

    def test_01_no_partitioning(self):
        self.check_cookies_api([
            {
                'description': 'first-party cookies without any partitioning',
                'domain': FIRST_DOMAIN,
                'detailsIn': {'firstPartyDomain': '', 'partitionKey': None},
                'expectedOut': UNPARTITIONED,
            },
            {
                'description': 'third-party cookies without any partitioning',
                'domain': THIRD_PARTY_DOMAIN,
                # Without (d)FPI, firstPartyDomain and partitionKey are optional.
                'detailsIn': {},
                'expectedOut': UNPARTITIONED,
            },
        ])

    def test_02_firstPartyIsolate(self):
        expected = {'firstPartyDomain': FIRST_DOMAIN_ETLD_PLUS_1, 'partitionKey': None}
        self.check_cookies_api([
            {
                'description': 'first-party cookies with FPI',
                'domain': FIRST_DOMAIN,
                'detailsIn': {'firstPartyDomain': FIRST_DOMAIN_ETLD_PLUS_1},
                'expectedOut': expected,
            },
            {
                'description': 'third-party cookies with FPI',
                'domain': THIRD_PARTY_DOMAIN,
                'detailsIn': {'firstPartyDomain': FIRST_DOMAIN_ETLD_PLUS_1},
                'expectedOut': expected,
            },
        ])

    def test_03_dfpi(self):
        self.routes['/framed'] = FRAMED_PARTITIONED
        site = f'http://{FIRST_DOMAIN_ETLD_PLUS_1}'
        self.check_cookies_api([
            {
                'description': 'first-party cookies with dFPI',
                'domain': FIRST_DOMAIN,
                # partitionKey is optional and expected to default to
                # unpartitioned.
                'detailsIn': {},
                'expectedOut': UNPARTITIONED,
            },
            {
                'description': 'third-party cookies with dFPI',
                'domain': THIRD_PARTY_DOMAIN,
                'detailsIn': {'partitionKey': {'topLevelSite': site}},
                'expectedOut': partitioned(site),
            },
        ])

    def test_04_dfpi_with_ip_and_port(self):
        self.routes['/framed'] = FRAMED_PARTITIONED
        local_ip_and_port = f'127.0.0.1:{self.server.port}'
        self.check_cookies_api([
            {
                'description': 'first-party cookies for IP with port',
                'domain': '127.0.0.1',
                'detailsIn': {'partitionKey': None},
                'expectedOut': UNPARTITIONED,
            },
            {
                'description': 'third-party cookies for IP with port',
                'domain': THIRD_PARTY_DOMAIN,
                'detailsIn': {'partitionKey': {'topLevelSite': f'http://{local_ip_and_port}'}},
                'expectedOut': partitioned('http://127.0.0.1'),
            },
        ], top_domain=local_ip_and_port)

    def test_05_dfpi_with_nested_subdomains(self):
        self.routes['/framed'] = FRAMED_PARTITIONED
        self.check_cookies_api([
            {
                'description': 'first-party cookies with DFPI at eTLD+many',
                'domain': FIRST_DOMAIN_ETLD_PLUS_MANY,
                'detailsIn': {'partitionKey': None},
                'expectedOut': UNPARTITIONED,
            },
            {
                'description': 'third-party cookies for first party with eTLD+many',
                'domain': THIRD_PARTY_DOMAIN,
                # Partitioned cookies are keyed by eTLD+1, so even if eTLD+many
                # is passed, then eTLD+1 is stored (and returned).
                'detailsIn': {
                    'partitionKey': {'topLevelSite': f'http://{FIRST_DOMAIN_ETLD_PLUS_MANY}'}},
                'expectedOut': partitioned(f'http://{FIRST_DOMAIN_ETLD_PLUS_1}'),
            },
        ], top_domain=FIRST_DOMAIN_ETLD_PLUS_MANY)

    def test_06_dfpi_with_non_default_use_site(self):
        self.routes['/framed'] = FRAMED_PARTITIONED
        site = f'https://{FIRST_DOMAIN_ETLD_PLUS_1}'
        self.check_cookies_api([
            {
                'description': 'first-party cookies with dFPI and use_site=false',
                'domain': FIRST_DOMAIN,
                'detailsIn': {'partitionKey': None},
                'expectedOut': UNPARTITIONED,
            },
            {
                'description': 'third-party cookies with dFPI and use_site=false',
                'domain': THIRD_PARTY_DOMAIN,
                'detailsIn': {'partitionKey': {'topLevelSite': site}},
                # When use_site=false, the scheme is not stored, and the
                # implementation just prepends "https" as a dummy scheme.
                'expectedOut': partitioned(site),
            },
        ])

    def test_07_dfpi_with_ip_and_port_and_non_default_use_site(self):
        self.routes['/framed'] = FRAMED_PARTITIONED
        self.check_cookies_api([
            {
                'description': 'first-party cookies for IP:port with dFPI+use_site=false',
                'domain': '127.0.0.1',
                'detailsIn': {'partitionKey': None},
                'expectedOut': UNPARTITIONED,
            },
            {
                'description': 'third-party cookies for IP:port with dFPI+use_site=false',
                'domain': THIRD_PARTY_DOMAIN,
                # When use_site=false, the scheme is not stored in the internal
                # representation of the partitionKey. So even though the web
                # page creates the cookie at HTTP, the cookies are still
                # detected when "https" is used.
                'detailsIn': {'partitionKey': {'topLevelSite': 'https://127.0.0.1'}},
                # When use_site=false, the scheme and port are not stored.
                # "https" is used as a dummy scheme, and the port is not used.
                'expectedOut': partitioned('https://127.0.0.1'),
            },
        ], top_domain=f'127.0.0.1:{self.server.port}')

    def test_08_dfpi_invalid_partitionKey(self):
        self.run_background(INVALID_PARTITION_KEY, ['cookies', '*://example.com/*', 'privacy'],
                            use_addon_manager='temporary')

    def test_09_dfpi_moz_extension(self):
        self.run_background(MOZ_EXTENSION, ['cookies', '*://example.com/*'])

    def test_10_dfpi_about_scheme_as_partitionKey(self):
        self.run_background(ABOUT_SCHEME, ['cookies', '*://example.com/*'])

    # Same-site frames are expected to be unpartitioned.
    # The cookies API can receive partitionKey and url that are same-site. While
    # such cookies won't be sent to websites in practice, we do want to verify
    # that the behavior is predictable.
    def test_11_url_is_same_site_as_partitionKey(self):
        # This loads a page with a frame at third.example.net (=
        # THIRD_PARTY_DOMAIN).
        page = self.open_tab(f'http://{THIRD_PARTY_DOMAIN}/top')
        self.browser.close_target(page)
        self.run_background(SAME_SITE, ['cookies', '*://third.example.net/'])

    def test_12_getAll_partitionKey(self):
        self.run_background(GET_ALL, ['cookies', '*://third.example.net/'])

    def test_13_getAll_partitionKey_hasCrossSiteAncestor(self):
        self.run_background(HAS_CROSS_SITE_ANCESTOR, [
            'cookies', '*://first.example.com/', '*://third.example.net/'])

    def test_14_no_unexpected_cookies_at_end_of_test(self):
        self.is_(json.dumps(self.left), '[]', 'Test should not leave any cookies')
