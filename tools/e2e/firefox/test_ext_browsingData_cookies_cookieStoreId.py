"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_browsingData_cookies_cookieStoreId.js.

The add-on's code is Firefox's, as it is. The test's own cookies, which
Firefox adds, checks and clears with Gecko's cookie service
(Services.cookies.add(), cookieExists() and removeAll()), are this browser's
cookie stores here, which a helper add-on reaches with the cookies API: an
add-on allowed in private windows, so that it reaches the private store too.
A cookie's originAttributes take this browser's form, its store:
{privateBrowsingId: 1} is firefox-private, and {userContextId: 1}, Firefox's
container 1, is Personal, as this browser's first, firefox-container-personal.
Services.cookies.add()'s result (nsICookieValidation's eOK, a Gecko
internal) is whether cookies.set() stored the cookie.

Firefox's test turns on the pref privacy.userContext.enabled; this browser's
containers are always on, so the port has no such step."""

import time

from extension_test_utils import JS, FirefoxTest

# "Normal" cookie
COOKIE_NORMAL = {
    'host': 'example.com',
    'name': 'test_cookie',
    'path': '/',
    'storeId': 'firefox-default',
}
# Private browsing cookie
COOKIE_PRIVATE = {
    'host': 'example.net',
    'name': 'test_cookie',
    'path': '/',
    'storeId': 'firefox-private',
}
# "firefox-container-1" cookie
COOKIE_CONTAINER = {
    'host': 'example.org',
    'name': 'test_cookie',
    'path': '/',
    'storeId': 'firefox-container-personal',
}

BACKGROUND = JS(r'''function background() {
    browser.test.onMessage.addListener(async (msg, options) => {
      if (msg == "removeCookies") {
        await browser.browsingData.removeCookies(options);
      } else {
        await browser.browsingData.remove(options, { cookies: true });
      }
      browser.test.sendMessage("cookiesRemoved");
    });
  }''')

# Services.cookies for the test's steps: add(), cookieExists() and
# removeAll(), on the stores of the cookies above.
COOKIE_SERVICE = JS(r'''function background() {
    const STORES = ["firefox-default", "firefox-private", "firefox-container-personal"];
    browser.test.onMessage.addListener(async (msg, cookie) => {
      if (msg == "add") {
        let added = await browser.cookies.set({
          url: `https://${cookie.host}${cookie.path}`,
          name: cookie.name,
          value: "test",
          expirationDate: cookie.expiry,
          storeId: cookie.storeId,
        });
        browser.test.sendMessage("added", added != null);
      } else if (msg == "exists") {
        let found = await browser.cookies.get({
          url: `https://${cookie.host}${cookie.path}`,
          name: cookie.name,
          storeId: cookie.storeId,
        });
        browser.test.sendMessage("exists", found != null);
      } else if (msg == "removeAll") {
        for (let storeId of STORES) {
          for (let c of await browser.cookies.getAll({ storeId })) {
            let host = c.domain.replace(/^\./, "");
            await browser.cookies.remove({
              url: `http${c.secure ? "s" : ""}://${host}${c.path}`,
              name: c.name,
              storeId,
            });
          }
        }
        browser.test.sendMessage("removedAll");
      }
    });
  }''')


class BrowsingDataCookiesCookieStoreIdTest(FirefoxTest):

    def cookie_exists(self, cookie):
        self.cookies.send_message('exists', cookie)
        return self.cookies.await_message('exists')

    def add_cookie(self, cookie):
        THE_FUTURE = time.time() + 5 * 60

        self.cookies.send_message('add', {**cookie, 'expiry': THE_FUTURE})
        self.is_(self.cookies.await_message('added'), True, 'Valid cookie')
        self.check(self.cookie_exists(cookie), f'Cookie {cookie["name"]} was created.')

    def set_up_cookies(self):
        self.cookies.send_message('removeAll')
        self.cookies.await_message('removedAll')

        self.add_cookie(COOKIE_NORMAL)
        self.add_cookie(COOKIE_PRIVATE)
        self.add_cookie(COOKIE_CONTAINER)

    def test_01_cookies(self):
        self.cookies = self.load_extension(
            incognito_override='spanning',
            manifest={'permissions': ['cookies', '<all_urls>']},
            background=COOKIE_SERVICE)
        self.cookies.startup()

        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'permissions': ['browsingData'],
            })

        exists = self.cookie_exists
        ok = self.check

        def test_removal_method(method):
            # Clear only "normal"/default cookies.
            self.set_up_cookies()

            extension.send_message(method, {'cookieStoreId': 'firefox-default'})
            extension.await_message('cookiesRemoved')

            ok(not exists(COOKIE_NORMAL), 'Normal cookie was removed')
            ok(exists(COOKIE_PRIVATE), 'Private cookie was not removed')
            ok(exists(COOKIE_CONTAINER), 'Container cookie was not removed')

            # Clear container cookie
            self.set_up_cookies()

            extension.send_message(method, {'cookieStoreId': 'firefox-container-personal'})
            extension.await_message('cookiesRemoved')

            ok(exists(COOKIE_NORMAL), 'Normal cookie was not removed')
            ok(exists(COOKIE_PRIVATE), 'Private cookie was not removed')
            ok(not exists(COOKIE_CONTAINER), 'Container cookie was removed')

            # Clear private cookie
            self.set_up_cookies()

            extension.send_message(method, {'cookieStoreId': 'firefox-private'})
            extension.await_message('cookiesRemoved')

            ok(exists(COOKIE_NORMAL), 'Normal cookie was not removed')
            ok(not exists(COOKIE_PRIVATE), 'Private cookie was removed')
            ok(exists(COOKIE_CONTAINER), 'Container cookie was not removed')

            # Clear container cookie with correct hostname
            self.set_up_cookies()

            extension.send_message(method, {
                'cookieStoreId': 'firefox-container-personal',
                'hostnames': ['example.org'],
            })
            extension.await_message('cookiesRemoved')

            ok(exists(COOKIE_NORMAL), 'Normal cookie was not removed')
            ok(exists(COOKIE_PRIVATE), 'Private cookie was not removed')
            ok(not exists(COOKIE_CONTAINER), 'Container cookie was removed')

            # Clear container cookie with incorrect hostname; nothing is removed
            self.set_up_cookies()

            extension.send_message(method, {
                'cookieStoreId': 'firefox-container-personal',
                'hostnames': ['example.com'],
            })
            extension.await_message('cookiesRemoved')

            ok(exists(COOKIE_NORMAL), 'Normal cookie was not removed')
            ok(exists(COOKIE_PRIVATE), 'Private cookie was not removed')
            ok(exists(COOKIE_CONTAINER), 'Container cookie was not removed')

            # Clear private cookie with correct hostname
            self.set_up_cookies()

            extension.send_message(method, {
                'cookieStoreId': 'firefox-private',
                'hostnames': ['example.net'],
            })
            extension.await_message('cookiesRemoved')

            ok(exists(COOKIE_NORMAL), 'Normal cookie was not removed')
            ok(not exists(COOKIE_PRIVATE), 'Private cookie was removed')
            ok(exists(COOKIE_CONTAINER), 'Container cookie was not removed')

            # Clear private cookie with incorrect hostname; nothing is removed
            self.set_up_cookies()

            extension.send_message(method, {
                'cookieStoreId': 'firefox-private',
                'hostnames': ['example.com'],
            })
            extension.await_message('cookiesRemoved')

            ok(exists(COOKIE_NORMAL), 'Normal cookie was not removed')
            ok(exists(COOKIE_PRIVATE), 'Private cookie was not removed')
            ok(exists(COOKIE_CONTAINER), 'Container cookie was not removed')

            # Clear private cookie by hostname
            self.set_up_cookies()

            extension.send_message(method, {
                'hostnames': ['example.net'],
            })
            extension.await_message('cookiesRemoved')

            ok(exists(COOKIE_NORMAL), 'Normal cookie was not removed')
            ok(not exists(COOKIE_PRIVATE), 'Private cookie was removed')
            ok(exists(COOKIE_CONTAINER), 'Container cookie was not removed')

        extension.startup()

        test_removal_method('removeCookies')
        test_removal_method('remove')

        extension.unload()
        self.cookies.unload()
