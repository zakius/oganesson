"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_runtime_onInstalled_and_onStartup.js.

The add-ons' code is Firefox's, as it is. A permanent add-on installs from a
signed .xpi, and the update is https and signed (head_updates.py). The user
disables and enables the add-on on chrome://extensions. Where Firefox changes
its homepage pref to start the stopped event page again, an add-on page starts
it (wakeup_background()).

Left out: onInstalled's "browser_update", since a test can't change this
browser's version, and Gecko's store of persistent listeners
(assertPersistentListeners())."""

import json
import time

from extension_test_utils import (
    EVENT_PAGE_ARGS, JS, TEST_API, TEST_API_FILE, FirefoxTest, generate_files,
)
from firefox.head_updates import UpdateTest

BACKGROUND = JS(r'''function background() {
  let onInstalledDetails = null;
  let onStartupFired = false;
  let eventPage = browser.runtime.getManifest().background.persistent === false;

  browser.runtime.onInstalled.addListener(details => {
    onInstalledDetails = details;
  });

  browser.runtime.onStartup.addListener(() => {
    onStartupFired = true;
  });

  browser.test.onMessage.addListener(message => {
    if (message === "get-on-installed-details") {
      onInstalledDetails = onInstalledDetails || { fired: false };
      browser.test.sendMessage("on-installed-details", onInstalledDetails);
    } else if (message === "did-on-startup-fire") {
      browser.test.sendMessage("on-startup-fired", onStartupFired);
    } else if (message === "reload-extension") {
      browser.runtime.reload();
    }
  });

  browser.runtime.onUpdateAvailable.addListener(() => {
    browser.test.sendMessage("reloading");
    browser.runtime.reload();
  });

  if (eventPage) {
    browser.runtime.onSuspend.addListener(() => {
      browser.test.sendMessage("suspended");
    });
    // an event we use to restart the background
    browser.browserSettings.homepageOverride.onChange.addListener(() => {
      browser.test.sendMessage("homepageOverride");
    });
  }
}''')


class RuntimeEventsBase(FirefoxTest):

    def ask(self, extension, message, reply, fired):
        """The add-on's answer to `message`. The browser sends onInstalled and
        onStartup just after the background loaded, so when `fired` is expected
        the port asks again for a moment."""
        deadline = time.monotonic() + 10
        while True:
            extension.send_message(message)
            answer = extension.await_message(reply)
            came = answer if isinstance(answer, bool) else answer.get('fired', True)
            if came or not fired or time.monotonic() > deadline:
                return answer
            time.sleep(0.2)

    def expect_events(self, extension, on_startup_fired, on_installed_fired,
                      on_installed_reason=None, on_installed_temporary=None,
                      on_installed_previous=None):
        details = self.ask(extension, 'get-on-installed-details', 'on-installed-details',
                           on_installed_fired)
        if on_installed_fired:
            self.is_(details.get('reason'), on_installed_reason,
                     'runtime.onInstalled fired with the correct reason')
            self.is_(details.get('temporary'), on_installed_temporary,
                     'runtime.onInstalled fired with the correct temporary flag')
            if on_installed_previous:
                self.is_(details.get('previousVersion'), on_installed_previous,
                         'runtime.onInstalled after update with correct previousVersion')
        else:
            self.is_(details.get('fired'), on_installed_fired,
                     'runtime.onInstalled should not have fired')

        fired = self.ask(extension, 'did-on-startup-fire', 'on-startup-fired', on_startup_fired)
        self.is_(fired, on_startup_fired,
                 f'Expected runtime.onStartup to {"" if on_startup_fired else "not "}fire')

    def load(self, extension_id, gecko=None, **manifest):
        return self.load_extension(
            manifest={
                'version': '1.0',
                'browser_specific_settings': {'gecko': {'id': extension_id, **(gecko or {})}},
                **manifest,
            },
            background=BACKGROUND)


class RuntimeOnInstalledTest(RuntimeEventsBase, UpdateTest):
    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)

    def restart(self, extension):
        """promiseRestartManager() and extension.awaitBackgroundStarted()."""
        extension.ready = False
        self.restart_browser()
        self.wait_reports(lambda: extension.ready, 'the background to load')

    def install_and_check(self, extension):
        self.install(extension)
        self.expect_events(extension, on_startup_fired=False, on_installed_fired=True,
                           on_installed_temporary=False, on_installed_reason='install')

    def test_01_should_fire_on_addon_update(self):
        extension_id = 'test_runtime_on_installed_addon_update@tests.mozilla.org'

        extension = self.load(
            extension_id, gecko={'update_url': 'https://example.com/test_update.json'})

        self.updates.routes['/test_update.json'] = (
            200, {'Content-Type': 'application/json'}, json.dumps({
                'addons': {
                    extension_id: {
                        'updates': [
                            {
                                'version': '2.0',
                                'update_link':
                                    'https://example.com/addons/test_runtime_on_installed-2.0.xpi',
                            },
                        ],
                    },
                },
            }).encode())

        # createTempWebExtensionFile(), and the server's registerFile().
        files = generate_files({
            'version': '2.0',
            'browser_specific_settings': {'gecko': {'id': extension_id}},
        }, BACKGROUND, None)
        files[TEST_API_FILE] = TEST_API.replace('%TOKEN%', extension.token)
        self.serve_xpi('/addons/test_runtime_on_installed-2.0.xpi', files)

        self.install_and_check(extension)

        self.is_(self.version(extension), '1.0',
                 'The installed addon has the correct version')

        extension.ready = False
        self.check_for_updates(extension)

        extension.await_message('reloading')

        self.wait_reports(lambda: extension.ready, 'the update to start')
        self.is_(self.version(extension), '2.0',
                 'The updated addon has the correct version')

        self.expect_events(extension, on_startup_fired=False, on_installed_fired=True,
                           on_installed_temporary=False, on_installed_reason='update',
                           on_installed_previous='1.0')

        extension.unload()

    # test_should_fire_on_browser_update, without the browser's updates.
    def test_02_should_fire_on_browser_start(self):
        extension = self.load('test_runtime_on_installed_browser_update@tests.mozilla.org')
        self.install_and_check(extension)

        # Restart the browser.
        self.restart(extension)
        self.expect_events(extension, on_startup_fired=True, on_installed_fired=False)

        extension.unload()

    def test_03_should_not_fire_on_reload(self):
        extension = self.load('test_runtime_on_installed_reload@tests.mozilla.org')
        self.install_and_check(extension)

        extension.ready = False
        extension.send_message('reload-extension')
        self.wait_reports(lambda: extension.ready, 'the add-on to reload')

        self.expect_events(extension, on_startup_fired=False, on_installed_fired=False)

        extension.unload()

    def test_04_should_not_fire_on_restart(self):
        extension = self.load('test_runtime_on_installed_restart@tests.mozilla.org')
        self.install_and_check(extension)

        extension.ready = False
        extension.set_enabled(False)
        extension.set_enabled(True)
        self.wait_reports(lambda: extension.ready, 'the add-on to start again')

        self.expect_events(extension, on_startup_fired=False, on_installed_fired=False)

        extension.unload()

    def test_05_runtime_eventpage(self):
        extension = self.load('test_runtime_eventpage@tests.mozilla.org',
                              permissions=['browserSettings'], background={'persistent': False})
        self.install_and_check(extension)

        # test onInstall does not fire after suspend
        self.suspend_and_wake(extension)
        self.expect_events(extension, on_startup_fired=False, on_installed_fired=False)

        # test onStartup is not primed but background starts automatically
        self.restart(extension)

        # test expectEvents
        self.expect_events(extension, on_startup_fired=True, on_installed_fired=False)

        # test onStarted does not fire after suspend
        self.suspend_and_wake(extension)
        self.expect_events(extension, on_startup_fired=False, on_installed_fired=False)

        extension.unload()

    def suspend_and_wake(self, extension):
        extension.terminate_background()
        extension.await_message('suspended')
        extension.ready = False
        extension.wakeup_background()
        self.wait_reports(lambda: extension.ready, 'the event page to start again')

    # Verify we don't regress the issue related to runtime.onStartup persistent
    # listener being cleared from the startup data as part of priming all listeners
    # while terminating the event page on idle timeout (Bug 1796586).
    def test_06_runtime_onStartup_eventpage(self):
        extension = self.load('test_eventpage_onStartup@tests.mozilla.org',
                              permissions=['browserSettings'], background={'persistent': False})
        self.install_and_check(extension)

        # Simulated idle timeout
        extension.terminate_background()
        extension.await_message('suspended')

        # test onStartup is not primed but background starts automatically
        self.restart(extension)
        self.expect_events(extension, on_startup_fired=True, on_installed_fired=False)

        extension.unload()


class RuntimeTemporaryTest(RuntimeEventsBase):

    def test_01_temporary_installation(self):
        extension = self.load('test_runtime_on_installed_addon_temporary@tests.mozilla.org')
        extension.startup()

        self.expect_events(extension, on_startup_fired=False, on_installed_fired=True,
                           on_installed_reason='install', on_installed_temporary=True)

        extension.unload()
