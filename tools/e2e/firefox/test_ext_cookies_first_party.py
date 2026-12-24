"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_cookies_first_party.html.

This browser has no first-party isolation (Firefox's pref
privacy.firstparty.isolate), so no cookie has a firstPartyDomain other than "",
and cookies.set() refuses one. The add-on's background is Firefox's, with the
steps that need such a cookie left out: those of "foo2" and "foo4" with their
first party, test_fpi_enabled, test_fpi_with_invalid_characters and
test_fpd_cookies_on_fpi_disabled."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''async function background() {
  const url = "http://ext-cookie-first-party.mochi.test/";
  const firstPartyDomain = "ext-cookie-first-party.mochi.test";

  const assertExpectedCookies = (expected, cookies, message) => {
    let matches = (cookie, expected) => {
      if (!cookie || !expected) {
        return cookie === expected; // true if both are null.
      }
      for (let key of Object.keys(expected)) {
        if (cookie[key] !== expected[key]) {
          return false;
        }
      }
      return true;
    };
    browser.test.assertEq(expected.length, cookies.length, `Got expected number of cookies - ${message}`);
    if (cookies.length !== expected.length) {
      return;
    }
    for (let expect of expected) {
      let foundCookies = cookies.filter(cookie => matches(cookie, expect));
      browser.test.assertEq(1, foundCookies.length,
                            `Expected cookie ${JSON.stringify(expect)} found - ${message}`);
    }
  };

  // Test when FPI is disabled.
  const test_fpi_disabled = async () => {
    let cookie, cookies;

    // set
    cookie = await browser.cookies.set({url, name: "foo1", value: "bar1"});
    assertExpectedCookies([
      {name: "foo1", value: "bar1", firstPartyDomain: ""},
    ], [cookie], "set: FPI off, w/ empty firstPartyDomain, non-FP cookie");

    // get
    // When FPI is disabled, missing key/null/undefined is equivalent to "".
    cookie = await browser.cookies.get({url, name: "foo1"});
    assertExpectedCookies([
      {name: "foo1", value: "bar1", firstPartyDomain: ""},
    ], [cookie], "get: FPI off, w/o firstPartyDomain, non-FP cookie");
    cookie = await browser.cookies.get({url, name: "foo1", firstPartyDomain: ""});
    assertExpectedCookies([
      {name: "foo1", value: "bar1", firstPartyDomain: ""},
    ], [cookie], "get: FPI off, w/ empty firstPartyDomain, non-FP cookie");
    cookie = await browser.cookies.get({url, name: "foo1", firstPartyDomain: null});
    assertExpectedCookies([
      {name: "foo1", value: "bar1", firstPartyDomain: ""},
    ], [cookie], "get: FPI off, w/ null firstPartyDomain, non-FP cookie");
    cookie = await browser.cookies.get({url, name: "foo1", firstPartyDomain: undefined});
    assertExpectedCookies([
      {name: "foo1", value: "bar1", firstPartyDomain: ""},
    ], [cookie], "get: FPI off, w/ undefined firstPartyDomain, non-FP cookie");

    // There is no match for non-FP cookies with name "foo2".
    cookie = await browser.cookies.get({url, name: "foo2"});
    assertExpectedCookies([null], [cookie], "get: FPI off, w/o firstPartyDomain, no cookie");
    cookie = await browser.cookies.get({url, name: "foo2", firstPartyDomain: ""});
    assertExpectedCookies([null], [cookie], "get: FPI off, w/ empty firstPartyDomain, no cookie");
    cookie = await browser.cookies.get({url, name: "foo2", firstPartyDomain: null});
    assertExpectedCookies([null], [cookie], "get: FPI off, w/ null firstPartyDomain, no cookie");
    cookie = await browser.cookies.get({url, name: "foo2", firstPartyDomain: undefined});
    assertExpectedCookies([null], [cookie], "get: FPI off, w/ undefined firstPartyDomain, no cookie");

    // getAll
    for (let extra of [{}, {url}, {domain: firstPartyDomain}]) {
      const prefix = `getAll(${JSON.stringify(extra)})`;
      cookies = await browser.cookies.getAll({...extra});
      assertExpectedCookies([
        {name: "foo1", value: "bar1", firstPartyDomain: ""},
      ], cookies, `${prefix}: FPI off, w/o firstPartyDomain, non-FP cookies`);
      cookies = await browser.cookies.getAll({...extra, firstPartyDomain: ""});
      assertExpectedCookies([
        {name: "foo1", value: "bar1", firstPartyDomain: ""},
      ], cookies, `${prefix}: FPI off, w/ empty firstPartyDomain, non-FP cookies`);
      cookies = await browser.cookies.getAll({...extra, firstPartyDomain: null});
      assertExpectedCookies([
        {name: "foo1", value: "bar1", firstPartyDomain: ""},
      ], cookies, `${prefix}: FPI off, w/ null firstPartyDomain, all cookies`);
      cookies = await browser.cookies.getAll({...extra, firstPartyDomain: undefined});
      assertExpectedCookies([
        {name: "foo1", value: "bar1", firstPartyDomain: ""},
      ], cookies, `${prefix}: FPI off, w/ undefined firstPartyDomain, all cookies`);
    }

    // remove
    cookie = await browser.cookies.remove({url, name: "foo1"});
    assertExpectedCookies([
      {url, name: "foo1", firstPartyDomain: ""},
    ], [cookie], "remove: FPI off, w/ empty firstPartyDomain, non-FP cookie");

    browser.test.sendMessage("test_fpi_disabled");
  };

  browser.test.onMessage.addListener((message) => {
    switch (message) {
      case "test_fpi_disabled": return test_fpi_disabled();
      default: return browser.test.notifyFail("unknown-message");
    }
  });
}''')


class CookiesFirstPartyTest(FirefoxTest):

    def test_01_first_party_domain(self):
        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'permissions': ['cookies', '*://ext-cookie-first-party.mochi.test/'],
            })
        extension.startup()
        extension.send_message('test_fpi_disabled')
        extension.await_message('test_fpi_disabled')
        extension.unload()
