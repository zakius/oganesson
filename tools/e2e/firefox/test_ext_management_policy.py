"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_management_policy.js.

The browser's enterprise installer takes CRXs. A CRX's key would
give it a different ID and turn off Firefox APIs. Install signed XPIs
in a fresh test profile and set their install location to the one
Chromium uses for a policy download before starting under the policy.
Check the installed types before letting the management script run.
Firefox's Install + Locked policy is ExtensionInstallForcelist here.
A policy manager can currently disable even a force-installed target
(dubna#510)."""

import json
from contextlib import contextmanager

from extension_test_utils import JS
from firefox.head_updates import UpdateTest

TARGET = 'test_management_addon@tests.mozilla.com'
TARGET_MANIFEST = {
    'name': 'Simple addon test',
    'version': '1.0',
    'description': 'test addon',
    'browser_specific_settings': {'gecko': {'id': TARGET}},
}


class ManagementPolicyTest(UpdateTest):

    @contextmanager
    def policy_profile(self, name):
        # The two policy sources must each see a fresh installation. The
        # manager cannot uninstall a force-installed add-on at teardown.
        browser = self.browser
        original = browser.profile
        browser.quit()
        browser.profile = browser.root / name
        browser.start()
        try:
            yield
        finally:
            browser.quit()
            self.read_reports()
            self.extensions.clear()
            browser.policies = {}
            browser.profile = original
            browser.start()

    def policy_run(self, test_id, script, *, locked=False, force_target=False):
        browser = self.browser
        target = self.load_extension(manifest=TARGET_MANIFEST, background=JS('() => {}'))
        self.install(target)
        manager = self.load_extension(
            manifest={
                'name': test_id,
                'browser_specific_settings': {'gecko': {'id': test_id}},
                'permissions': ['management'],
            },
            background=JS('''async function (run, target) {
    // The first launch installs the XPI. Run Firefox's checks at policy startup.
    try {
      const self = await browser.management.getSelf();
      if (self.installType === "admin") {
        const addon = await browser.management.get(target);
        browser.test.sendMessage("target-type", addon.installType);
        await run(target);
      }
    } catch (e) {
      browser.test.sendMessage("script-error", String(e));
    }
  }''', script, json.dumps(TARGET)))
        manager.on_message('script-error', self.fail)
        self.install(manager)
        browser.quit()
        path = browser.profile / 'Default/Preferences'
        prefs = json.loads(path.read_text())
        forced = [manager.id, target.id] if force_target else [manager.id]
        for addon_id in forced:
            prefs['extensions']['settings'][addon_id]['location'] = 7  # ExternalPolicyDownload
        path.write_text(json.dumps(prefs))
        url = 'https://example.com/update.xml'
        if locked:
            browser.policies = {'ExtensionInstallForcelist': [f'{manager.id};{url}']}
        else:
            browser.policies = {'ExtensionSettings': {
                addon_id: {'installation_mode': 'force_installed', 'update_url': url}
                for addon_id in forced
            }}
        browser.start()
        self.assertEqual(manager.await_message('target-type', timeout=10),
                         'admin' if force_target else 'normal')
        manager.await_message('done', timeout=10)
        self.assertEqual(manager.messages, [])

    def test_enterprise_management_works(self):
        script = '''async function background(TEST_ADDON_ID) {
    let addon = await browser.management.get(TEST_ADDON_ID);
    browser.test.assertTrue(addon.enabled, "addon is enabled");
    await browser.management.setEnabled(addon.id, false);
    addon = await browser.management.get(TEST_ADDON_ID);
    browser.test.assertFalse(addon.enabled, "addon is disabled");
    // Disabling an already-disabled add-on is a no-op, not an error.
    await browser.management.setEnabled(addon.id, false);
    await browser.management.setEnabled(addon.id, true);
    addon = await browser.management.get(TEST_ADDON_ID);
    browser.test.assertTrue(addon.enabled, "addon is enabled");
    browser.test.sendMessage("done");
  }'''
        for locked in (False, True):
            with self.subTest(locked=locked), self.policy_profile('locked' if locked else 'settings'):
                self.policy_run('test_management_policy@tests.mozilla.com', script, locked=locked)

    def test_enterprise_management_force_installed_addon(self):
        script = '''async function background(TEST_ADDON_ID) {
    let addon = await browser.management.get(TEST_ADDON_ID);
    browser.test.assertTrue(addon.enabled, "addon is enabled");
    await browser.test.assertRejects(
      browser.management.setEnabled(TEST_ADDON_ID, false),
      `Cannot disable add-on ${TEST_ADDON_ID}: disallowed by enterprise policy`,
      "setEnabled should fail for a force-installed add-on"
    );
    addon = await browser.management.get(TEST_ADDON_ID);
    browser.test.assertTrue(addon.enabled, "addon is still enabled");
    browser.test.sendMessage("done");
  }'''
        with self.policy_profile('forced'):
            self.policy_run('test_management_policy_force_installed@tests.mozilla.com',
                            script, force_target=True)

    def test_no_enterprise_management_fails(self):
        target = self.load_extension(manifest=TARGET_MANIFEST)
        target.startup()
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'test_management_no_policy@tests.mozilla.com'}},
                'permissions': ['management'],
            },
            background=JS('''async function background(TEST_ADDON_ID) {
    let addon = await browser.management.get(TEST_ADDON_ID);
    browser.test.assertTrue(addon.enabled, "addon is enabled");
    await browser.test.assertRejects(
      browser.management.setEnabled(addon.id, false),
      "setEnabled can only be used for themes or by addons installed by enterprise policy",
      "setEnabled should fail"
    );
    addon = await browser.management.get(TEST_ADDON_ID);
    browser.test.assertTrue(addon.enabled, "addon is still enabled");
    browser.test.sendMessage("done");
  }''', json.dumps(TARGET)))
        extension.startup()
        extension.await_message('done')
        extension.unload()
        target.unload()
