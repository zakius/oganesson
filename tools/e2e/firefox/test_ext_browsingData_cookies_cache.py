"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_browsingData_cookies_cache.js.

The add-ons' code is Firefox's, as it is. The test's own steps have this
browser's form:
- Firefox's cookies, from Gecko's cookie service, come from a helper add-on
  with the cookies API.
- Firefox writes its cache entries with SiteDataTestUtils, for the disk and
  the memory cache of each domain. This browser has one HTTP cache, so /disk
  and /memory are two responses of a local server that a page of the domain
  fetches. hasCacheEntry() asks for them from the cache only, in a new tab,
  whose process holds no copy of its own. Each setup fetches them past the
  cache, so it doesn't clear the cache first.

Firefox's test sets privacy.reduceTimerPrecision for its own clock, which has
no counterpart here."""

import time

from extension_test_utils import JS, FirefoxTest

DOMAINS = ('example.net', 'example.org', 'example.com')
COOKIE = {'host': 'example.com', 'name': 'test_cookie'}
COOKIE_NET = {'host': 'example.net', 'name': 'test_cookie'}
COOKIE_ORG = {'host': 'example.org', 'name': 'test_cookie'}

CACHE_BACKGROUND = JS(r'''function background() {
    browser.test.onMessage.addListener(async msg => {
      if (msg == "removeCache") {
        await browser.browsingData.removeCache({});
      } else {
        await browser.browsingData.remove({}, { cache: true });
      }
      browser.test.sendMessage("cacheRemoved");
    });
  }''')

COOKIES_BACKGROUND = JS(r'''function background() {
    browser.test.onMessage.addListener(async (msg, options) => {
      if (msg == "removeCookies") {
        await browser.browsingData.removeCookies(options);
      } else {
        await browser.browsingData.remove(options, { cookies: true });
      }
      browser.test.sendMessage("cookiesRemoved");
    });
  }''')

CACHE_AND_COOKIES_BACKGROUND = JS(r'''function background() {
    browser.test.onMessage.addListener(async options => {
      await browser.browsingData.remove(options, {
        cache: true,
        cookies: true,
      });
      browser.test.sendMessage("cacheAndCookiesRemoved");
    });
  }''')

# Services.cookies' add(), cookieExists() and removeAll().
COOKIE_SERVICE = JS(r'''function background() {
    const url = cookie => `https://${cookie.host || cookie.domain}/`;
    browser.test.onMessage.addListener(async (msg, cookie) => {
      if (msg == "add") {
        let added = await browser.cookies.set({
          url: url(cookie),
          name: cookie.name,
          value: "test",
          expirationDate: Date.now() / 1000 + 10000,
        });
        browser.test.sendMessage("added", added != null);
      } else if (msg == "exists") {
        let found = await browser.cookies.get({ url: url(cookie), name: cookie.name });
        browser.test.sendMessage("exists", found != null);
      } else {
        for (let c of await browser.cookies.getAll({})) {
          await browser.cookies.remove({ url: url(c), name: c.name });
        }
        browser.test.sendMessage("removedAll");
      }
    });
  }''')

FETCH = "Promise.all(['/disk', '/memory'].map(path => fetch(path, {cache: 'reload'})" \
        '.then(response => response.text()))).then(() => true)'
CACHED = "Promise.all(['/disk', '/memory'].map(path => fetch(path, " \
         "{cache: 'only-if-cached', mode: 'same-origin'}).then(() => true, () => false)))"
CACHEABLE = (200, {'Content-Type': 'text/plain', 'Cache-Control': 'max-age=3600'}, b'cached')


class BrowsingDataCookiesCacheTest(FirefoxTest):
    hosts = DOMAINS
    routes = {
        '/': (200, {'Content-Type': 'text/html', 'Cache-Control': 'no-store'},
              b'<!DOCTYPE html><title>page</title>'),
        '/disk': CACHEABLE,
        '/memory': CACHEABLE,
    }

    def start_cookie_service(self):
        self.cookies = self.load_extension(
            manifest={'permissions': ['cookies', '<all_urls>']}, background=COOKIE_SERVICE)
        self.cookies.startup()

    def cookie_exists(self, cookie):
        self.cookies.send_message('exists', cookie)
        return self.cookies.await_message('exists')

    def add_cookie(self, cookie):
        self.cookies.send_message('add', cookie)
        self.is_(self.cookies.await_message('added'), True, 'Valid cookie')
        self.check(self.cookie_exists(cookie), f'Cookie {cookie["name"]} was created.')

    def set_up_cookies(self):
        self.cookies.send_message('removeAll')
        self.cookies.await_message('removedAll')

        # Add a cookie which will end up with an older creationTime.
        self.old_cookie = {**COOKIE, 'name': str(int(time.time() * 1000))}
        self.add_cookie(self.old_cookie)
        time.sleep(0.01)
        self.since = int(time.time() * 1000)
        time.sleep(0.01)

        # Add a cookie which will end up with a more recent creationTime.
        self.add_cookie(COOKIE)

        # Add cookies for different domains.
        self.add_cookie(COOKIE_NET)
        self.add_cookie(COOKIE_ORG)

    def in_page(self, domain, expression):
        page = self.open_tab(f'http://{domain}/')
        try:
            return page.eval(expression)
        finally:
            self.browser.close_target(page)

    def set_up_cache(self):
        for domain in DOMAINS:
            self.in_page(domain, FETCH)

    def has_cache_entry(self, domain):
        disk, memory = self.in_page(domain, CACHED)
        self.is_(disk, memory, f'For {domain} either both or neither caches need to exists.')
        return disk

    def check_cookies(self, **expected):
        """Whether each cookie is still there: `old`, `com`, `net`, `org`."""
        cookies = {'old': self.old_cookie, 'com': COOKIE, 'net': COOKIE_NET, 'org': COOKIE_ORG}
        for name, exists in expected.items():
            self.is_(self.cookie_exists(cookies[name]), exists,
                     f'The {name} cookie was {"not " if exists else ""}removed.')

    def check_cache(self, net, org, com):
        for domain, exists in (('example.net', net), ('example.org', org), ('example.com', com)):
            self.is_(self.has_cache_entry(domain), exists,
                     f'{domain} cache was {"not " if exists else ""}removed')

    def test_01_cache(self):
        extension = self.load_extension(
            background=CACHE_BACKGROUND,
            manifest={
                'permissions': ['browsingData'],
            })
        extension.startup()

        # Not in Firefox's test: that the setup does fill the cache.
        self.set_up_cache()
        self.check_cache(True, True, True)

        for method in ('removeCache', 'remove'):
            self.set_up_cache()
            extension.send_message(method)
            extension.await_message('cacheRemoved')
            self.check_cache(False, False, False)

        extension.unload()

    def test_02_cookies(self):
        self.start_cookie_service()
        extension = self.load_extension(
            background=COOKIES_BACKGROUND,
            manifest={
                'permissions': ['browsingData'],
            })
        extension.startup()

        for method in ('removeCookies', 'remove'):
            # Clear cookies with a recent since value.
            self.set_up_cookies()
            extension.send_message(method, {'since': self.since})
            extension.await_message('cookiesRemoved')
            self.check_cookies(old=True, com=False)

            # Clear cookies with an old since value.
            self.set_up_cookies()
            self.add_cookie(COOKIE)
            extension.send_message(method, {'since': self.since - 100000})
            extension.await_message('cookiesRemoved')
            self.check_cookies(old=False, com=False)

            # Clear cookies with no since value and valid originTypes.
            self.set_up_cookies()
            extension.send_message(
                method, {'originTypes': {'unprotectedWeb': True, 'protectedWeb': False}})
            extension.await_message('cookiesRemoved')
            self.check_cookies(old=False, com=False)

        extension.unload()

    def test_03_cache_and_cookies(self):
        self.start_cookie_service()
        extension = self.load_extension(
            background=CACHE_AND_COOKIES_BACKGROUND,
            manifest={
                'permissions': ['browsingData'],
            })
        extension.startup()

        def remove(options):
            extension.send_message(options)
            extension.await_message('cacheAndCookiesRemoved')

        # Clear cache and cookies with a recent since value.
        self.set_up_cookies()
        self.set_up_cache()
        remove({'since': self.since})
        self.check_cookies(old=True, com=False)
        # Cache does not support |since| and deletes everything!
        self.check_cache(False, False, False)

        # Clear cache and cookies with an old since value.
        self.set_up_cookies()
        self.set_up_cache()
        remove({'since': self.since - 100000})
        # Cache does not support |since| and deletes everything!
        self.check_cache(False, False, False)
        self.check_cookies(old=False, com=False)

        # Clear cache and cookies with hostnames value.
        self.set_up_cookies()
        self.set_up_cache()
        remove({'hostnames': ['example.net', 'example.org', 'unknown.com']})
        self.check_cookies(com=True, net=False, org=False)
        self.check_cache(False, False, True)

        # Clear cache and cookies with (empty) hostnames value.
        self.set_up_cookies()
        self.set_up_cache()
        remove({'hostnames': []})
        self.check_cookies(com=True, net=True, org=True)
        self.check_cache(True, True, True)

        # Clear cache and cookies with both hostnames and since values.
        self.set_up_cache()
        self.set_up_cookies()
        remove({'hostnames': ['example.com'], 'since': self.since})
        self.check_cookies(old=True, com=False, net=True, org=True)
        self.check_cache(True, True, False)

        # Clear cache and cookies with no since or hostnames value.
        self.set_up_cache()
        self.set_up_cookies()
        remove({})
        self.check_cookies(com=False, old=False, net=False, org=False)
        self.check_cache(False, False, False)

        extension.unload()
