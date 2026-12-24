"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_permissions_api.js.

The add-ons' code is Firefox's, as it is. Firefox turns its permission prompt
off; here the user clicks Allow. The list of optional permissions, which
Firefox takes from its schemas, is the ones of this browser that Firefox's
list has too, without those that Firefox's test ignores. Where Firefox's test
changes a permission in ExtensionPermissions itself, the add-on's own page
asks for it or gives it up. Firefox's restart of the add-on manager is a
restart of the browser with the add-on from its profile. terminateBackground()
is the event page stopping when idle, quick with EVENT_PAGE_ARGS.

Left out: test_geo_permissions, since geolocation can't be optional in Chromium,
which gives an add-on its location when it loads and until it unloads, so that
permissions.remove() wouldn't take it back;
test_database_updated_for_data_collection; and the checks of Gecko's own code:
its site permissions, its store, StartupCache, primed listeners, telemetry and
the database of its add-on manager.
"""

import json
import time

from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest
from firefox.head_permissions import EMPTY_PAGE, request, restart, visible_buttons
from firefox.test_ext_browserSettings import FIREFOX_PREFS

OPTIONAL_PERMISSIONS = [
    'bookmarks',
    'browserSettings',
    'browsingData',
    'cookies',
    'downloads',
    'history',
    'idle',
    'notifications',
    'privacy',
    'proxy',
    'sessions',
    'topSites',
    'webNavigation',
    'webRequest',
]


class PermissionsApiTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)

    def test_01_api_on_permissions_changed(self):
        extension = self.load_extension(
            background=JS('''async function background() {
    let manifest = browser.runtime.getManifest();
    let permObj = { permissions: manifest.optional_permissions, origins: [] };

    function verifyPermissions(enabled) {
      for (let perm of manifest.optional_permissions) {
        browser.test.assertEq(
          enabled,
          !!browser[perm],
          `${perm} API is ${
            enabled ? "injected" : "removed"
          } after permission request`
        );
      }
    }

    browser.permissions.onAdded.addListener(details => {
      browser.test.assertEq(
        JSON.stringify(details.permissions),
        JSON.stringify(manifest.optional_permissions),
        "expected permissions added"
      );
      verifyPermissions(true);
      browser.test.sendMessage("added");
    });

    browser.permissions.onRemoved.addListener(details => {
      browser.test.assertEq(
        JSON.stringify(details.permissions),
        JSON.stringify(manifest.optional_permissions),
        "expected permissions removed"
      );
      verifyPermissions(false);
      browser.test.sendMessage("removed");
    });

    browser.test.onMessage.addListener((msg, enabled) => {
      if (msg === "request") {
        browser.permissions.request(permObj);
      } else if (msg === "verify_access") {
        verifyPermissions(enabled);
        browser.test.sendMessage("verified");
      } else if (msg === "revoke") {
        browser.permissions.remove(permObj);
      }
    });
  }'''),
            manifest={'optional_permissions': OPTIONAL_PERMISSIONS},
            use_addon_manager='permanent')
        extension.startup()

        def remove_permissions():
            extension.send_message('revoke')
            extension.await_message('removed')

        request(self, extension, 'added', 'request')
        remove_permissions()
        request(self, extension, 'added', 'request')

        # Verify access on restart
        restart(self, extension)
        extension.send_message('verify_access', True)
        extension.await_message('verified')
        remove_permissions()
        extension.send_message('verify_access', False)
        extension.await_message('verified')
        extension.unload()

    def cache_is_enabled(self):
        """cacheIsEnabled()."""
        prefs = self.browser.profile_prefs()
        return (FIREFOX_PREFS['browser.cache.disk.enable'](prefs)
                and FIREFOX_PREFS['browser.cache.memory.enable'](prefs))

    def test_02_browserSetting_permissions(self):
        extension = self.load_extension(
            background=JS('''async function background() {
    const permObj = { permissions: ["browserSettings"] };
    browser.test.onMessage.addListener(async msg => {
      if (msg === "request") {
        await browser.permissions.request(permObj);
        await browser.browserSettings.cacheEnabled.set({ value: false });
      } else if (msg === "remove") {
        await browser.permissions.remove(permObj);
      }
      browser.test.sendMessage("done");
    });
  }'''),
            manifest={'optional_permissions': ['browserSettings']},
            use_addon_manager='permanent')
        extension.startup()
        self.is_(self.cache_is_enabled(), True, 'setting is not set after startup')

        request(self, extension, 'done', 'request')
        self.is_(self.cache_is_enabled(), False, 'setting was set after request')

        extension.send_message('remove')
        extension.await_message('done')
        self.is_(self.cache_is_enabled(), True, 'setting is reset after remove')

        request(self, extension, 'done', 'request')
        self.is_(self.cache_is_enabled(), False, 'setting was set after request')

        restart(self, extension)
        extension.send_message('remove')
        extension.await_message('done')
        self.is_(self.cache_is_enabled(), True, 'setting is reset after remove')
        extension.unload()

    def test_03_permissions_event_page(self):
        extension = self.load_extension(
            manifest={
                'optional_permissions': ['privacy'],
                'background': {'persistent': False},
            },
            files=EMPTY_PAGE,
            background=JS('''function background() {
        browser.permissions.onAdded.addListener(details => {
          browser.test.sendMessage("added", details);
        });

        browser.permissions.onRemoved.addListener(details => {
          browser.test.sendMessage("removed", details);
        });
      }'''))
        extension.startup()
        page = self.open_tab(f'chrome-extension://{extension.id}/empty.html')
        perm_obj = {'permissions': ['privacy'], 'origins': [], 'data_collection': []}

        # enable the permissions while the background is stopped
        extension.terminate_background()
        page.eval(f'void chrome.permissions.request({json.dumps(perm_obj)})')

        def added():
            for button in visible_buttons(self, 'Allow'):
                self.browser.click_view(button)
            return any(message[0] == 'added' for message in extension.messages)
        self.wait_reports(added, 'the added event')
        self.is_(extension.await_message('added'), perm_obj, 'got added event')

        # remove the permissions while the background is stopped
        extension.terminate_background()
        page.eval(f'void chrome.permissions.remove({json.dumps(perm_obj)})')
        self.is_(extension.await_message('removed'), perm_obj, 'got removed event')

        self.browser.close_target(page)
        extension.unload()

    def test_04_permissions_request_idle_suspend(self):
        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
                'optional_permissions': ['browserSettings'],
            },
            background=JS('''async function background() {
      browser.test.onMessage.addListener(async () => {
        browser.test.log("Calling permissions.request().");
        await browser.permissions.request({ permissions: ["browserSettings"] });
        browser.test.log("permissions.request() resolved.");
        browser.test.sendMessage("done");
      });
    }'''))
        extension.startup()
        page = self.browser.extension_background(extension.id)
        page.eval('void __fxtestDeliver(["request"])')
        page.close()
        self.browser.wait_view('MdTextButton', Text='Allow')
        # Normally the background page would idle out: after 15 seconds at
        # most with EVENT_PAGE_ARGS.
        time.sleep(20)
        self.browser.click_view(visible_buttons(self, 'Allow')[0])
        extension.await_message('done')
        extension.unload()

    def grant(self, page, permissions):
        """ExtensionPermissions.add(): the add-on's page asks, and the user
        clicks Allow, until the add-on's background says that it has them."""
        page.eval(f'void chrome.permissions.request({json.dumps(permissions)})')

        def added():
            for button in visible_buttons(self, 'Allow'):
                self.browser.click_view(button)
            return any(message[0] == 'added' for message in self.extensions[-1].messages)
        self.wait_reports(added, 'the added event')
        return self.extensions[-1].await_message('added')

    def test_05_get_all_with_data_collection(self):
        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
                'permissions': ['bookmarks'],
                'browser_specific_settings': {'gecko': {'data_collection_permissions': {
                    # "none" shouldn't be added to the list of data collection
                    # permissions returned by `getAll()`.
                    'required': ['none'],
                    'optional': ['technicalAndInteraction', 'locationInfo'],
                }}},
            },
            files=EMPTY_PAGE,
            background=JS('''async function background() {
    browser.test.onMessage.addListener(async msg => {
      browser.test.assertEq("getAll", msg, "expected correct message");
      const permissions = await browser.permissions.getAll();
      browser.test.sendMessage("all", permissions);
    });

    browser.permissions.onAdded.addListener(details => {
      browser.test.sendMessage("added", details);
    });

    browser.permissions.onRemoved.addListener(details => {
      browser.test.sendMessage("removed", details);
    });

    browser.test.sendMessage("ready");
  }'''))
        extension.startup()
        extension.await_message('ready')

        def verify_data_collection(expected):
            extension.send_message('getAll')
            self.is_(extension.await_message('all'),
                     {'permissions': ['bookmarks'], 'origins': [], 'data_collection': expected},
                     'expected permissions with data collection')

        page = self.open_tab(f'chrome-extension://{extension.id}/empty.html')
        technical = {'permissions': [], 'origins': [],
                     'data_collection': ['technicalAndInteraction']}
        self.is_(self.grant(page, technical), technical, 'expected new permissions granted')
        verify_data_collection(['technicalAndInteraction'])

        # Grant another optional data collection permission.
        both = {**technical, 'data_collection': ['technicalAndInteraction', 'locationInfo']}
        self.is_(self.grant(page, both), {**technical, 'data_collection': ['locationInfo']},
                 'expected new permissions granted')
        verify_data_collection(['technicalAndInteraction', 'locationInfo'])

        # Revoke all optional data collection permissions.
        page.eval(f'void chrome.permissions.remove({json.dumps(both)})')
        self.is_(extension.await_message('removed'), both, 'expected permissions revoked')
        verify_data_collection([])

        self.browser.close_target(page)
        extension.unload()

    def test_06_get_all_with_required_data_collection(self):
        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
                'permissions': ['bookmarks'],
                'browser_specific_settings': {'gecko': {'data_collection_permissions': {
                    'required': ['bookmarksInfo'],
                    'optional': ['technicalAndInteraction', 'locationInfo'],
                }}},
            },
            files={**EMPTY_PAGE, 'added.js': JS('''() => {
        browser.permissions.onAdded.addListener(() => browser.test.sendMessage("added"));
      }'''), 'empty.html': EMPTY_PAGE['empty.html'] + '<script src="added.js"></script>'},
            background=JS('''async function background() {
    browser.test.onMessage.addListener(async msg => {
      browser.test.assertEq("getAll", msg, "expected correct message");
      const permissions = await browser.permissions.getAll();
      browser.test.sendMessage("all", permissions);
    });

    browser.test.sendMessage("ready");
  }'''))
        extension.startup()
        extension.await_message('ready')

        def verify_data_collection(expected, message):
            extension.send_message('getAll')
            self.is_(extension.await_message('all'),
                     {'permissions': ['bookmarks'], 'origins': [], 'data_collection': expected},
                     message)
        verify_data_collection(['bookmarksInfo'],
                               'expected permissions with required data collection')

        page = self.open_tab(f'chrome-extension://{extension.id}/empty.html')
        self.grant(page, {'data_collection': ['technicalAndInteraction']})
        verify_data_collection(['bookmarksInfo', 'technicalAndInteraction'],
                               'expected permissions with newly added data collection')
        self.browser.close_target(page)
        extension.unload()

    def test_07_request_with_data_collection(self):
        extension = self.load_extension(
            background=JS('''async function background() {
    browser.test.onMessage.addListener(async msg => {
      if (msg === "request-good") {
        await browser.permissions.request({
          data_collection: ["technicalAndInteraction"],
        });

        const permissions = await browser.permissions.getAll();
        browser.test.sendMessage(`${msg}:done`, permissions);
        return;
      }

      if (msg === "request-invalid") {
        try {
          browser.permissions.request({
            data_collection: ["invalid-permission"],
          });
          browser.test.fail("expected error");
        } catch (err) {
          browser.test.assertTrue(
            /Error processing data_collection.0: Value "invalid-permission" must either:/.test(
              err.message
            ),
            "expected error"
          );
        }
        browser.test.sendMessage(`${msg}:done`);
        return;
      }

      if (msg === "request-bad") {
        await browser.test.assertRejects(
          browser.permissions.request({
            data_collection: ["healthInfo"],
          }),
          /Cannot request data collection permission healthInfo since it was not declared in data_collection_permissions.optional/,
          "Expected rejection"
        );
        browser.test.sendMessage(`${msg}:done`);
        return;
      }

      browser.test.fail(`Got unexpected msg "${msg}"`);
    });

    browser.test.sendMessage("ready");
  }'''),
            manifest={
                'manifest_version': 2,
                'browser_specific_settings': {
                    'gecko': {
                        'data_collection_permissions': {
                            'optional': ['technicalAndInteraction', 'locationInfo'],
                        },
                    },
                },
            })
        extension.startup()
        extension.await_message('ready')
        request(self, extension, 'request-bad:done', 'request-bad')
        request(self, extension, 'request-invalid:done', 'request-invalid')

        # The second time it is granted already.
        for asked in (True, False):
            permissions, prompted = request(self, extension, 'request-good:done', 'request-good')
            self.assertEqual(prompted, asked)
            self.is_(permissions, {'permissions': [], 'origins': [],
                                   'data_collection': ['technicalAndInteraction']},
                     'expected permissions with data collection')
        extension.unload()

    def test_08_contains_data_collection(self):
        extension = self.load_extension(
            manifest={
                'manifest_version': 2,
                'optional_permissions': ['bookmarks', 'http://*.mozilla.org/*'],
                'browser_specific_settings': {'gecko': {'data_collection_permissions': {
                    'optional': ['technicalAndInteraction', 'locationInfo'],
                }}},
            },
            background=JS('''async function background() {
    browser.test.onMessage.addListener(async (msg, arg) => {
      if (msg === "contains") {
        const result = await browser.permissions.contains(arg);
        browser.test.sendMessage(`${msg}:done`, result);
        return;
      }

      if (msg === "request") {
        await browser.permissions.request(arg);
        browser.test.sendMessage(`${msg}:done`);
        return;
      }

      if (msg === "remove") {
        await browser.permissions.remove(arg);
        browser.test.sendMessage(`${msg}:done`);
        return;
      }

      browser.test.fail(`Got unexpected msg "${msg}"`);
    });

    browser.test.sendMessage("ready");
  }'''))
        extension.startup()
        extension.await_message('ready')

        technical = {'data_collection': ['technicalAndInteraction']}
        location = {'data_collection': ['locationInfo']}
        both = {'data_collection': ['technicalAndInteraction', 'locationInfo']}
        bookmarks = {'permissions': ['bookmarks']}
        origin = {'origins': ['http://*.mozilla.org/*']}
        all_permissions = {**bookmarks, **origin, **both}
        combinations = [bookmarks, origin, {**bookmarks, **origin}, technical, location, both,
                        {**bookmarks, **both}, {**bookmarks, **location}, all_permissions]

        def contains(permissions, expected, message):
            extension.send_message('contains', permissions)
            self.is_(extension.await_message('contains:done'), expected,
                     f'{message}: {permissions}')

        for permissions in combinations:
            contains(permissions, False, 'Expected permission to not be granted')

        # request a single data collection permission
        request(self, extension, 'request:done', 'request', technical)
        contains(technical, True, 'Expected permission to be granted')
        contains({**bookmarks, **technical}, False,
                 "Expected false because bookmarks isn't granted")

        # request an API permission
        request(self, extension, 'request:done', 'request', bookmarks)
        contains({**bookmarks, **technical}, True, 'Expected permissions to be granted')
        contains({**origin, **technical}, False, "Expected false because origin isn't granted")

        # remove data collection permission
        extension.send_message('remove', technical)
        extension.await_message('remove:done')
        contains(technical, False, 'Expected permission to not be granted')

        # request all optional permissions
        request(self, extension, 'request:done', 'request', all_permissions)
        for permissions in combinations:
            contains(permissions, True, 'Expected permission to be granted')

        # remove all
        extension.send_message('remove', all_permissions)
        extension.await_message('remove:done')
        for permissions in combinations:
            contains(permissions, False, 'Expected permission to not be granted')
        extension.unload()
