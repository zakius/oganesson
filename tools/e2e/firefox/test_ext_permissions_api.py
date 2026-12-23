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

geolocation can't be optional in Chromium, so test_geo_permissions fails.
data_collection is always empty: this browser's prompts don't ask for
Firefox's data collection permissions, and a request for one resolves false.

Left out: the tasks that grant data collection permissions; and the checks of
Gecko's own code: its site permissions, its store, StartupCache, primed
listeners, telemetry and the database of its add-on manager.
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

    def test_02_geo_permissions(self):
        extension = self.load_extension(
            background=JS('''async function background() {
    const permObj = { permissions: ["geolocation"] };
    browser.test.onMessage.addListener(async msg => {
      if (msg === "request") {
        await browser.permissions.request(permObj);
      } else if (msg === "remove") {
        await browser.permissions.remove(permObj);
      }
      let result = await browser.permissions.contains(permObj);
      browser.test.sendMessage("done", result);
    });
  }'''),
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'geo-test@test'}},
                'optional_permissions': ['geolocation'],
            })
        extension.startup()
        result, _ = request(self, extension, 'done', 'request')
        self.is_(result, True, 'permission granted')
        extension.send_message('remove')
        self.is_(extension.await_message('done'), False, 'permission revoked')
        extension.unload()

    def cache_is_enabled(self):
        """cacheIsEnabled()."""
        prefs = self.browser.profile_prefs()
        return (FIREFOX_PREFS['browser.cache.disk.enable'](prefs)
                and FIREFOX_PREFS['browser.cache.memory.enable'](prefs))

    def test_03_browserSetting_permissions(self):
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

    def test_04_permissions_event_page(self):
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

    def test_05_permissions_request_idle_suspend(self):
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

    def test_06_request_with_data_collection(self):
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
        extension.unload()
