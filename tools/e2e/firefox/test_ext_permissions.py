"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_permissions.js.

The add-ons' code is Firefox's, as it is. optionalPermissionsPromptHandler is
the user, who clicks Allow or Deny in the prompt, and Firefox's restart of the
add-on manager is a restart of the browser with the add-on from its profile.
In the update tasks, the new version is loaded over the old one.

data_collection is always empty: this browser's prompts don't ask for
Firefox's data collection permissions.

Left out: the tasks for Firefox's prefs that change who grants a Manifest V3
add-on's host permissions (extensions.originControls.grantByDefault, and
granted_host_permissions, which only a temporary or privileged add-on has in
Firefox): here the install grants them, as in Firefox with the pref on. With
them goes the removal of required host permissions, which Chromium leaves to
the user. Also left out are the tasks and checks of Gecko's own code: its
store of permissions, StartupCache, ExtensionPermissions.normalizeOptional(),
the names and texts of its permissions, and what its update prompt gets.
"""

from extension_test_utils import JS, FirefoxTest
from firefox.head_permissions import request, restart

REQUIRED_PERMISSIONS = ['downloads']
REQUIRED_ORIGINS = ['*://site.com/', '*://*.domain.com/']
REQUIRED_ORIGINS_NORMALIZED = ['*://site.com/*', '*://*.domain.com/*']
OPTIONAL_PERMISSIONS = ['idle', 'clipboardWrite']
OPTIONAL_ORIGINS = ['http://optionalsite.com/', 'https://*.optionaldomain.com/']
OPTIONAL_ORIGINS_NORMALIZED = ['http://optionalsite.com/*', 'https://*.optionaldomain.com/*']
CS_ORIGIN = 'https://test2.example.com/*'


class PermissionsTest(FirefoxTest):

    def call(self, extension, method, arg=None):
        extension.send_message(method, arg)
        return extension.await_message(f'{method}.result')

    def test_01_permissions_on_startup(self):
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {
                    'gecko': {'id': '@permissionTest'},
                },
                'permissions': ['tabs'],
            },
            use_addon_manager='permanent',
            background=JS('''async function background() {
      let perms = await browser.permissions.getAll();
      browser.test.sendMessage("permissions", perms);
    }'''))
        extension.startup()
        perms = extension.await_message('permissions')
        self.assertEqual(perms['permissions'], ['tabs'], 'one permission')

        restart(self, extension)
        perms = extension.await_message('permissions')
        self.assertEqual(perms['permissions'], ['tabs'], 'one permission')
        extension.unload()

    def check_permissions(self, manifest_version, use_optional_host_permissions=False):
        """test_permissions()."""
        manifest = {
            'manifest_version': manifest_version,
            'permissions': REQUIRED_PERMISSIONS,
            'host_permissions': REQUIRED_ORIGINS,
            'optional_permissions': OPTIONAL_PERMISSIONS + OPTIONAL_ORIGINS,
        }
        if use_optional_host_permissions:
            manifest['optional_permissions'] = OPTIONAL_PERMISSIONS
            manifest['optional_host_permissions'] = OPTIONAL_ORIGINS
        extension = self.load_extension(
            background=JS('''function background() {
    browser.test.onMessage.addListener(async (method, arg) => {
      if (method == "getAll") {
        let perms = await browser.permissions.getAll();
        let url = browser.runtime.getURL("*");
        perms.origins = perms.origins.filter(i => i != url);
        browser.test.sendMessage("getAll.result", perms);
      } else if (method == "contains") {
        let result = await browser.permissions.contains(arg);
        browser.test.sendMessage("contains.result", result);
      } else if (method == "request") {
        try {
          let result = await browser.permissions.request(arg);
          browser.test.sendMessage("request.result", {
            status: "success",
            result,
          });
        } catch (err) {
          browser.test.sendMessage("request.result", {
            status: "error",
            message: err.message,
          });
        }
      } else if (method == "remove") {
        let result = await browser.permissions.remove(arg);
        browser.test.sendMessage("remove.result", result);
      }
    });
  }'''),
            manifest=manifest,
            use_addon_manager='permanent')
        extension.startup()

        def call(method, arg=None):
            return self.call(extension, method, arg)

        def call_with_input(arg, accept=True):
            return request(self, extension, 'request.result', 'request', arg, accept=accept)[0]

        result = call('getAll')
        self.is_(result['permissions'], REQUIRED_PERMISSIONS, 'required permissions')
        self.is_(result['origins'], REQUIRED_ORIGINS_NORMALIZED, 'required origins')

        for perm in REQUIRED_PERMISSIONS:
            self.is_(call('contains', {'permissions': [perm]}), True,
                     f'contains() returns true for fixed permission {perm}')
        for origin in REQUIRED_ORIGINS:
            self.is_(call('contains', {'origins': [origin]}), True,
                     f'contains() returns true for fixed origin {origin}')

        # None of the optional permissions should be available yet
        for perm in OPTIONAL_PERMISSIONS:
            self.is_(call('contains', {'permissions': [perm]}), False,
                     f'contains() returns false for permission {perm}')
        for origin in OPTIONAL_ORIGINS:
            self.is_(call('contains', {'origins': [origin]}), False,
                     f'contains() returns false for origin {origin}')

        self.is_(call('contains', {'permissions': REQUIRED_PERMISSIONS + OPTIONAL_PERMISSIONS}),
                 False,
                 'contains() returns false for a mix of available and unavailable permissions')

        perm = OPTIONAL_PERMISSIONS[0]
        result = call('request', {'permissions': [perm]})
        self.assertEqual(result['status'], 'error',
                         'request() fails if not called from an event handler')
        self.assertRegex(result['message'], 'request may only be called from a user input handler')
        self.is_(call('contains', {'permissions': [perm]}), False,
                 'Permission requested outside an event handler was not granted')

        result = call_with_input({'permissions': ['notifications']})
        self.assertEqual(result['status'], 'error',
                         'request() for permission not in optional_permissions should fail')
        self.assertRegex(result['message'], 'since it was not declared in optional_permissions')

        # Check request() when the prompt is canceled. Chromium grants idle,
        # which has no warning, without a prompt, so an origin comes with it.
        result = call_with_input({'permissions': [perm], 'origins': OPTIONAL_ORIGINS[:1]},
                                 accept=False)
        self.is_(result, {'status': 'success', 'result': False},
                 'request() returned false for rejected permission')
        self.is_(call('contains', {'permissions': [perm]}), False,
                 'Rejected permission was not granted')

        # Call request() and accept the prompt
        result = call_with_input({
            'permissions': OPTIONAL_PERMISSIONS,
            'origins': OPTIONAL_ORIGINS,
        })
        self.is_(result, {'status': 'success', 'result': True},
                 'request() returned true for accepted permissions')

        # Verify that requesting a permission/origin in the wrong field fails
        result = call_with_input({'permissions': OPTIONAL_ORIGINS})
        self.assertEqual(result['status'], 'error',
                         'Requesting an origin as a permission should fail')
        self.assertRegex(result['message'],
                         r'Type error for parameter permissions \(Error processing permissions')
        result = call_with_input({'origins': OPTIONAL_PERMISSIONS})
        self.assertEqual(result['status'], 'error',
                         'Requesting a permission as an origin should fail')
        self.assertRegex(result['message'],
                         r'Type error for parameter permissions \(Error processing origins')

        all_permissions = {
            'permissions': REQUIRED_PERMISSIONS + OPTIONAL_PERMISSIONS,
            'origins': REQUIRED_ORIGINS_NORMALIZED + OPTIONAL_ORIGINS_NORMALIZED,
            'data_collection': [],
        }
        self.is_(call('getAll'), all_permissions,
                 'getAll() returns required and runtime requested permissions')
        self.is_(call('contains', {**all_permissions, 'data_collection': []}), True,
                 'contains() returns true for runtime requested permissions')

        # Restart extension, verify permissions are still present.
        restart(self, extension)
        self.is_(call('getAll'), all_permissions,
                 'Runtime requested permissions are still present after restart')

        # Check remove()
        self.is_(call('remove', {'permissions': OPTIONAL_PERMISSIONS}), True, 'remove() succeeded')
        perms = {
            'permissions': REQUIRED_PERMISSIONS,
            'origins': REQUIRED_ORIGINS_NORMALIZED + OPTIONAL_ORIGINS_NORMALIZED,
            'data_collection': [],
        }
        self.is_(call('getAll'), perms, 'Expected permissions remain after removing some')

        self.is_(call('remove', {'origins': OPTIONAL_ORIGINS}), True, 'remove() succeeded')
        perms['origins'] = REQUIRED_ORIGINS_NORMALIZED
        self.is_(call('getAll'), perms, 'Back to default permissions after removing more')

        # Restart again, verify optional permissions state is still preserved.
        restart(self, extension)
        self.is_(call('getAll'), perms, 'Expected the same permissions after restart.')
        extension.unload()

    def test_02_normal_mv2(self):
        self.check_permissions(2)

    def test_03_normal_mv3(self):
        self.check_permissions(3)

    def test_04_mv3_optional_host_permissions(self):
        self.check_permissions(3, use_optional_host_permissions=True)

    def test_05_startup(self):
        background = JS('''async function background() {
    browser.test.onMessage.addListener(async perms => {
      await browser.permissions.request(perms);
      browser.test.sendMessage("requested");
    });

    let all = await browser.permissions.getAll();
    let url = browser.runtime.getURL("*");
    all.origins = all.origins.filter(i => i != url);
    browser.test.sendMessage("perms", all);
  }''')
        perms1 = {'permissions': ['clipboardRead', 'tabs']}
        perms2 = {'origins': ['https://site2.com/*']}
        extension1 = self.load_extension(
            background=background,
            manifest={'optional_permissions': perms1['permissions']},
            use_addon_manager='permanent')
        extension2 = self.load_extension(
            background=background,
            manifest={'optional_permissions': perms2['origins']},
            use_addon_manager='permanent')
        extension1.startup()
        extension1.await_message('perms')
        # Loading the second one restarts the browser, and so the first.
        extension2.startup()
        extension1.await_message('perms')
        extension2.await_message('perms')

        request(self, extension1, 'requested', perms1)
        request(self, extension2, 'requested', perms2)

        self.restart_from_profile()
        for extension, permissions in ((extension1, perms1), (extension2, perms2)):
            self.is_(extension.await_message('perms'),
                     {'permissions': [], 'origins': [], 'data_collection': [], **permissions},
                     'Extension got correct permissions on startup')
        extension1.unload()
        extension2.unload()

    # Test that we don't prompt for permissions an extension already has.
    def already_granted(self, manifest_version):
        """test_alreadyGranted()."""
        required_permissions = ['geolocation']
        required_origins = ['*://required-host.com/', '*://*.required-domain.com/']
        extension = self.load_extension(
            background=JS('''function background() {
      browser.test.sendMessage("ready", browser.runtime.getURL("page.html"));
    }'''),
            manifest={
                'manifest_version': manifest_version,
                'permissions': required_permissions,
                'host_permissions': required_origins,
                'optional_permissions': [
                    *required_permissions,
                    *required_origins,
                    'clipboardRead',
                    '*://optional-host.com/',
                    '*://*.optional-domain.com/',
                ],
            },
            files={
                'page.html': '<html><head><script src="page.js"></script></head></html>',
                'page.js': JS('''function pageScript() {
    browser.test.onMessage.addListener(async (msg, arg) => {
      if (msg == "request") {
        let result = await browser.permissions.request(arg);
        browser.test.sendMessage("request.result", result);
      } else if (msg == "remove") {
        let result = await browser.permissions.remove(arg);
        browser.test.sendMessage("remove.result", result);
      } else if (msg == "close") {
        window.close();
      }
    });

    browser.test.sendMessage("page-ready");
  }'''),
            })
        extension.startup()
        page = self.open_tab(extension.await_message('ready'))
        extension.await_message('page-ready')

        def check_request(arg, expect_prompt, msg):
            result, prompted = request(self, extension, 'request.result', 'request', arg, page=page)
            self.is_(result, True, 'request() call succeeded')
            self.is_(prompted, expect_prompt, f'permission prompt for {msg}')

        check_request({'permissions': ['geolocation']}, False, 'required permission from manifest')
        check_request({'origins': ['http://required-host.com/']}, False,
                      'origin permission from manifest')
        check_request({'origins': ['http://host.required-domain.com/']}, False,
                      'wildcard origin permission from manifest')
        check_request({'permissions': ['clipboardRead']}, True, 'optional permission')
        check_request({'permissions': ['clipboardRead']}, False,
                      'already granted optional permission')
        check_request({'origins': ['http://optional-host.com/']}, True, 'optional origin')
        check_request({'origins': ['http://optional-host.com/']}, False,
                      'already granted origin permission')
        check_request({'origins': ['http://*.optional-domain.com/']}, True,
                      'optional wildcard origin')
        check_request({'origins': ['http://*.optional-domain.com/']}, False,
                      'already granted optional wildcard origin')
        check_request({'origins': ['http://host.optional-domain.com/']}, False,
                      'host matching optional wildcard origin')

        self.browser.close_target(page)
        extension.unload()

    def test_06_alreadyGranted_mv2(self):
        self.already_granted(2)

    def test_07_alreadyGranted_mv3(self):
        self.already_granted(3)

    # Check <all_urls> used as an optional API permission.
    def test_08_optional_all_urls(self):
        extension = self.load_extension(
            manifest={'optional_permissions': ['<all_urls>']},
            background=JS('''function background() {
      browser.test.onMessage.addListener(async () => {
        let before = !!browser.tabs.captureVisibleTab;
        let granted = await browser.permissions.request({
          origins: ["<all_urls>"],
        });
        let after = !!browser.tabs.captureVisibleTab;

        browser.test.sendMessage("results", [before, granted, after]);
      });
    }'''))
        extension.startup()
        (before, granted, after), _ = request(self, extension, 'results', 'request')
        self.is_(before, False,
                 'captureVisibleTab() unavailable before optional permission request()')
        self.is_(granted, True, 'request() for optional permissions granted')
        self.is_(after, True, 'captureVisibleTab() available after optional permission request()')
        extension.unload()

    # Check when content_script match patterns are treated as optional origins.
    def content_script_is_optional(self, manifest_version):
        """test_content_script_is_optional()."""
        extension = self.load_extension(
            background=JS('''function background() {
    browser.test.onMessage.addListener(async (msg, arg) => {
      if (msg == "request") {
        try {
          let result = await browser.permissions.request(arg);
          browser.test.sendMessage("result", result);
        } catch (e) {
          browser.test.sendMessage("result", e.message);
        }
      }
      if (msg === "getAll") {
        let result = await browser.permissions.getAll(arg);
        browser.test.sendMessage("granted", result);
      }
    });
  }'''),
            manifest={
                'manifest_version': manifest_version,
                'content_scripts': [
                    {
                        'matches': [CS_ORIGIN],
                        'js': [],
                    },
                ],
            })
        extension.startup()

        extension.send_message('getAll')
        initial = extension.await_message('granted')
        self.is_(initial['origins'], [] if manifest_version < 3 else [CS_ORIGIN],
                 'Origins granted on install.')

        result, _ = request(self, extension, 'result', 'request', {
            'permissions': [],
            'origins': [CS_ORIGIN],
        })
        if manifest_version < 3:
            self.is_(result, f'Cannot request origin permission for {CS_ORIGIN} since it was not '
                     'declared in the manifest',
                     'Content script match pattern is not a requestable optional origin in MV2')
        else:
            self.is_(result, True, 'request() for optional permissions succeeded')

        extension.send_message('getAll')
        granted = extension.await_message('granted')
        self.is_(granted['origins'], [] if manifest_version < 3 else [CS_ORIGIN],
                 'Granted content script origin in MV3.')
        extension.unload()

    def test_09_content_script_is_optional_mv2(self):
        self.content_script_is_optional(2)

    def test_10_content_script_is_optional_mv3(self):
        self.content_script_is_optional(3)

    def permissions_prompt(self, manifest_version):
        """test_permissions_prompt()."""
        background = JS('''function background() {
    browser.test.onMessage.addListener(async (msg, arg) => {
      if (msg == "request") {
        let result = await browser.permissions.request(arg);
        browser.test.sendMessage("result", result);
      }
      if (msg === "getAll") {
        let result = await browser.permissions.getAll(arg);
        browser.test.sendMessage("granted", result);
      }
    });
  }''')
        manifest = {
            'name': 'permissions test',
            'description': 'permissions test',
            'manifest_version': manifest_version,
            'version': '1.0',
            'browser_specific_settings': {'gecko': {'id': f'prompt-{manifest_version}@test'}},
            'permissions': ['tabs'],
            'host_permissions': ['https://test1.example.com/*'],
            'optional_permissions': ['clipboardWrite', '<all_urls>'],
        }
        extension = self.load_extension(background=background, manifest={
            **manifest,
            'content_scripts': [
                {
                    'matches': ['https://test2.example.com/*'],
                    'js': [],
                },
            ],
        })
        extension.startup()
        result, _ = request(self, extension, 'result', 'request', {
            'permissions': ['clipboardWrite'],
            'origins': ['https://test2.example.com/*'],
        })
        self.is_(result, True, 'request() for optional permissions succeeded')

        updated = self.load_extension(background=background, manifest={
            **manifest,
            'version': '2.0',
            'permissions': ['browsingData', 'tabs'],
            'host_permissions': ['https://test1.example.com/*', 'https://test3.example.com/'],
        })
        updated.startup()
        updated.send_message('getAll')
        granted = updated.await_message('granted')
        expected = ['https://test1.example.com/*', 'https://test2.example.com/*',
                    'https://test3.example.com/*']
        self.is_(sorted(granted['origins']), expected, 'Granted origins persisted after update.')
        extension.unload()
        updated.unload()

    def test_11_permissions_prompt_mv2(self):
        self.permissions_prompt(2)

    def test_12_permissions_prompt_mv3(self):
        self.permissions_prompt(3)

    # Check that internal permissions can not be set and are not returned by the API.
    def test_13_internal_permissions(self):
        extension = self.load_extension(
            background=JS('''function background() {
    browser.test.onMessage.addListener(async (method, arg) => {
      try {
        if (method == "getAll") {
          let perms = await browser.permissions.getAll();
          browser.test.sendMessage("getAll.result", perms);
        } else if (method == "contains") {
          let result = await browser.permissions.contains(arg);
          browser.test.sendMessage("contains.result", {
            status: "success",
            result,
          });
        } else if (method == "request") {
          let result = await browser.permissions.request(arg);
          browser.test.sendMessage("request.result", {
            status: "success",
            result,
          });
        } else if (method == "remove") {
          let result = await browser.permissions.remove(arg);
          browser.test.sendMessage("remove.result", result);
        }
      } catch (err) {
        browser.test.sendMessage(`${method}.result`, {
          status: "error",
          message: err.message,
        });
      }
    });
  }'''),
            manifest={
                'name': 'permissions test',
                'description': 'permissions test',
                'manifest_version': 2,
                'version': '1.0',
                'permissions': [],
            },
            incognito_override='spanning')
        perm = 'internal:privateBrowsingAllowed'
        extension.startup()

        result = self.call(extension, 'getAll')
        self.is_(perm in result['permissions'], False, 'internal not returned')

        error = r'Type error for parameter permissions \(Error processing permissions'
        for method in ('contains', 'remove'):
            result = self.call(extension, method, {'permissions': [perm]})
            self.assertRegex(result['message'], error, f'Unable to {method} internal permission')
        result, _ = request(self, extension, 'request.result', 'request',
                            {'permissions': [perm], 'origins': []})
        self.assertRegex(result['message'], error, 'Unable to request internal permission')
        extension.unload()

    def test_14_onAdded_all_urls(self):
        extension = self.load_extension(
            background=JS('''function background() {
      browser.test.onMessage.addListener(async () => {
        let result = await browser.permissions.request({
          permissions: [],
          origins: ["<all_urls>"],
        });
        browser.test.sendMessage("result", result);
      });
      browser.permissions.onAdded.addListener(async permissions => {
        browser.test.sendMessage("onAdded", permissions);
      });
      browser.test.sendMessage("ready");
    }'''),
            manifest={'optional_permissions': ['<all_urls>']})
        extension.startup()
        extension.await_message('ready')
        result, _ = request(self, extension, 'result', 'request')
        self.is_(result, True, 'request() for optional permissions succeeded')
        perms = extension.await_message('onAdded')
        self.is_(perms['origins'], ['<all_urls>'], 'Got expected origins.')
        self.is_(perms['permissions'], [], 'Not expecting api permissions.')
        extension.unload()
