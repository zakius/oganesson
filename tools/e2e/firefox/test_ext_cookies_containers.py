"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_cookies_containers.html.

The add-on's background is Firefox's, but for the container: Firefox's
container 1 is Personal, as this browser's first, whose cookieStoreId is
firefox-container-personal. Firefox's setup task turns on the pref
privacy.userContext.enabled; this browser's containers are always on, so the
port has no setup."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''async function background() {
    // Sometimes there is a cookie without name/value when running tests.
    let cookiesAtStart = await browser.cookies.getAll({storeId: "firefox-default"});

    function assertExpected(expected, cookie) {
      for (let key of Object.keys(cookie)) {
        browser.test.assertTrue(key in expected, `found property ${key}`);
        browser.test.assertEq(expected[key], cookie[key], `property value for ${key} is correct`);
      }
      browser.test.assertEq(Object.keys(expected).length, Object.keys(cookie).length, "all expected properties found");
    }

    const TEST_URL = "http://example.org/";
    const THE_FUTURE = Math.round(Date.now()/1000) + 5 * 60;

    let expected = {
      name: "name1",
      value: "value1",
      domain: "example.org",
      hostOnly: true,
      path: "/",
      secure: false,
      httpOnly: false,
      sameSite: "unspecified",
      session: false,
      expirationDate: THE_FUTURE,
      storeId: "firefox-container-personal",
      firstPartyDomain: "",
      partitionKey: null,
    };

    let cookie = await browser.cookies.set({
      url: TEST_URL, name: "name1", value: "value1",
      expirationDate: THE_FUTURE, storeId: "firefox-container-personal",
    });
    browser.test.assertEq("firefox-container-personal", cookie.storeId, "the cookie has the correct storeId");

    cookie = await browser.cookies.get({url: TEST_URL, name: "name1"});
    browser.test.assertEq(null, cookie, "get() without storeId returns null");

    cookie = await browser.cookies.get({url: TEST_URL, name: "name1", storeId: "firefox-container-personal"});
    assertExpected(expected, cookie);

    let cookies = await browser.cookies.getAll({storeId: "firefox-default"});
    browser.test.assertEq(0, cookiesAtStart.length - cookies.length, "getAll() with default storeId hasn't added cookies");

    cookies = await browser.cookies.getAll({storeId: "firefox-container-personal"});
    browser.test.assertEq(1, cookies.length, "one cookie found for matching domain");
    assertExpected(expected, cookies[0]);

    let details = await browser.cookies.remove({url: TEST_URL, name: "name1", storeId: "firefox-container-personal"});
    assertExpected({url: TEST_URL, name: "name1", storeId: "firefox-container-personal", firstPartyDomain: "", partitionKey: null}, details);

    cookie = await browser.cookies.get({url: TEST_URL, name: "name1", storeId: "firefox-container-personal"});
    browser.test.assertEq(null, cookie, "removed cookie not found");

    browser.test.notifyPass("cookies");
  }''')


class CookiesContainersTest(FirefoxTest):

    def test_01_cookie_containers(self):
        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'permissions': ['cookies', '*://example.org/'],
            })

        extension.startup()
        extension.await_finish('cookies')
        extension.unload()
