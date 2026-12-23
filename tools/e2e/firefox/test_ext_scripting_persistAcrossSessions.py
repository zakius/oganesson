"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_scripting_persistAcrossSessions.js.

The add-ons' code is Firefox's, as it is. A restart of Firefox's add-on
manager is a restart of the browser here, with the add-on from the profile
(restart_from_profile()). Firefox then starts the background of the Manifest
V3 add-on too, which has no listener to wait for an event with; this browser
doesn't start an event page without an event, so the port does
(wakeup_background()).

The add-ons ask for no hosts, so the scripts never run: the tests check only
what is registered, through the add-ons. Left out: every look into Gecko's
store of the scripts (assertNumScriptsInStore()) and its startup cache flag;
and the tasks that only test those: test_scriptingstore_rkv_recovery_rename,
test_persisted_scripts_cleared_on_addon_updates and
content_scripts_persist_across_restart_race, whose add-on registers a file
that it doesn't have, which this browser refuses.

Left out too: test_reload_extension. Firefox's add-on is an installed one,
which keeps its scripts when it reloads. The test's is unpacked here, and a
reload installs an unpacked add-on again, which drops them.
"""


from extension_test_utils import JS, FirefoxTest


class ScriptingPersistAcrossSessionsTest(FirefoxTest):

    def make_extension(self, manifest=None, **other_props):
        return self.load_extension(
            manifest={'manifest_version': 2, 'permissions': ['scripting'], **(manifest or {})},
            use_addon_manager='permanent',
            **other_props)

    def verify_register_content_scripts(self, manifest_version):
        extension = self.make_extension(
            manifest={'manifest_version': manifest_version},
            background=JS('''async function background() {
      let scripts = await browser.scripting.getRegisteredContentScripts();

      // Only register the content script if it wasn't registered before. Since
      // there is only one script, we don't check its ID.
      if (!scripts.length) {
        const script = {
          id: "script",
          js: ["script.js"],
          matches: ["http://*/*/file_sample.html"],
          persistAcrossSessions: true,
        };

        await browser.scripting.registerContentScripts([script]);
        browser.test.sendMessage("script-registered");
        return;
      }

      browser.test.assertEq(1, scripts.length, "expected 1 registered script");
      browser.test.sendMessage("script-already-registered");
    }'''),
            files={'script.js': ''})

        extension.startup()
        extension.await_message('script-registered')

        self.restart_from_profile()
        if manifest_version == 3:
            extension.wakeup_background()

        extension.await_message('script-already-registered')

        extension.unload()

    def test_01_registerContentScripts_mv2(self):
        self.verify_register_content_scripts(2)

    def test_02_registerContentScripts_mv3(self):
        self.verify_register_content_scripts(3)

    def verify_update_content_scripts(self, manifest_version):
        extension = self.make_extension(
            manifest={'manifest_version': manifest_version},
            background=JS('''async function background() {
      let scripts = await browser.scripting.getRegisteredContentScripts();

      // Only register the content script if it wasn't registered before. Since
      // there is only one script, we don't check its ID.
      if (!scripts.length) {
        const script = {
          id: "script",
          js: ["script.js"],
          matches: ["http://*/*/file_sample.html"],
          persistAcrossSessions: true,
        };

        await browser.scripting.registerContentScripts([script]);
        browser.test.sendMessage("script-registered");
        return;
      }

      browser.test.assertEq(1, scripts.length, "expected 1 registered script");
      await browser.scripting.updateContentScripts([
        { id: scripts[0].id, persistAcrossSessions: false },
      ]);
      browser.test.sendMessage("script-updated");
    }'''),
            files={'script.js': ''})

        extension.startup()
        extension.await_message('script-registered')

        # Simulate a new session.
        self.restart_from_profile()
        if manifest_version == 3:
            extension.wakeup_background()

        extension.await_message('script-updated')

        # Simulate another new session.
        self.restart_from_profile()
        if manifest_version == 3:
            extension.wakeup_background()

        extension.await_message('script-registered')

        extension.unload()

    def test_03_updateContentScripts(self):
        self.verify_update_content_scripts(2)

    def test_04_updateContentScripts_mv3(self):
        self.verify_update_content_scripts(3)

    def verify_unregister_content_scripts(self, manifest_version):
        extension = self.make_extension(
            manifest={'manifest_version': manifest_version},
            background=JS('''async function background() {
      let scripts = await browser.scripting.getRegisteredContentScripts();

      // Only register the content script if it wasn't registered before. Since
      // there is only one script, we don't check its ID.
      if (!scripts.length) {
        const script = {
          id: "script",
          js: ["script.js"],
          matches: ["http://*/*/file_sample.html"],
          persistAcrossSessions: true,
        };

        await browser.scripting.registerContentScripts([script]);
        browser.test.sendMessage("script-registered");
        return;
      }

      browser.test.assertEq(1, scripts.length, "expected 1 registered script");
      await browser.scripting.unregisterContentScripts();
      browser.test.sendMessage("script-unregistered");
    }'''),
            files={'script.js': ''})

        extension.startup()
        extension.await_message('script-registered')

        # Simulate a new session.
        self.restart_from_profile()
        if manifest_version == 3:
            extension.wakeup_background()

        # Script should be still persisted...
        # ...and we should now enter the second branch of the background script.
        extension.await_message('script-unregistered')

        # Simulate another new session.
        self.restart_from_profile()
        if manifest_version == 3:
            extension.wakeup_background()

        extension.await_message('script-registered')

        extension.unload()

    def test_05_unregisterContentScripts(self):
        self.verify_unregister_content_scripts(2)

    def test_06_unregisterContentScripts_mv3(self):
        self.verify_unregister_content_scripts(3)

    def test_07_disable_and_reenable_extension(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      let scripts = await browser.scripting.getRegisteredContentScripts();

      // Only register the content script if it wasn't registered before. Since
      // there is only one script, we don't check its ID.
      if (!scripts.length) {
        const script = {
          id: "script",
          js: ["script.js"],
          matches: ["http://*/*/file_sample.html"],
          persistAcrossSessions: true,
        };

        await browser.scripting.registerContentScripts([script]);
        browser.test.sendMessage("script-registered");
        return;
      }

      browser.test.assertEq(1, scripts.length, "expected 1 registered script");
      browser.test.sendMessage("script-already-registered");
    }'''),
            files={'script.js': ''})

        extension.startup()
        extension.await_message('script-registered')

        extension.set_enabled(False)
        extension.set_enabled(True)

        extension.await_message('script-already-registered')

        extension.unload()

    def test_08_updateContentScripts_persistAcrossSessions_true(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      const script = {
        id: "script",
        js: ["script-1.js"],
        matches: ["http://*/*/file_sample.html"],
        persistAcrossSessions: false,
      };

      const scripts = await browser.scripting.getRegisteredContentScripts();

      browser.test.onMessage.addListener(async msg => {
        switch (msg) {
          case "persist-script":
            await browser.scripting.updateContentScripts([
              { id: script.id, persistAcrossSessions: true },
            ]);
            browser.test.sendMessage(`${msg}-done`);
            break;

          case "add-new-js":
            await browser.scripting.updateContentScripts([
              { id: script.id, js: ["script-1.js", "script-2.js"] },
            ]);
            browser.test.sendMessage(`${msg}-done`);
            break;

          case "verify-script":
            // We expect a single registered script, which is the one declared
            // above but at this point we should have 2 JS files and the
            // `persistAcrossSessions` option set to `true`.
            browser.test.assertEq(
              JSON.stringify([
                {
                  id: script.id,
                  allFrames: false,
                  matches: script.matches,
                  matchOriginAsFallback: false,
                  runAt: "document_idle",
                  world: "ISOLATED",
                  persistAcrossSessions: true,
                  cssOrigin: "author",
                  js: ["script-1.js", "script-2.js"],
                },
              ]),
              JSON.stringify(scripts),
              "expected scripts"
            );
            browser.test.sendMessage(`${msg}-done`);
            break;

          default:
            browser.test.fail(`unexpected message: ${msg}`);
        }
      });

      // Only register the content script if it wasn't registered before. Since
      // there is only one script, we don't check its ID.
      if (!scripts.length) {
        await browser.scripting.registerContentScripts([script]);
        browser.test.sendMessage("script-registered");
      } else {
        browser.test.sendMessage("script-already-registered");
      }
    }'''),
            files={'script-1.js': '', 'script-2.js': ''})

        extension.startup()
        extension.await_message('script-registered')

        # Simulate a new session.
        self.restart_from_profile()

        # We expect the script to be registered again because it isn't persisted.
        extension.await_message('script-registered')

        # We now tell the background script to update the script to persist it
        # across sessions.
        extension.send_message('persist-script')
        extension.await_message('persist-script-done')

        # Simulate another new session. We expect the content script to be already
        # registered since it was persisted in the previous (simulated) session.
        self.restart_from_profile()

        extension.await_message('script-already-registered')

        # We tell the background script to update the content script with a new JS
        # file and we don't change the `persistAcrossSessions` option.
        extension.send_message('add-new-js')
        extension.await_message('add-new-js-done')

        # Simulate another new session. We expect the content script to have 2 JS
        # files and to be registered since it was persisted in the previous
        # (simulated) session and we didn't update the option.
        self.restart_from_profile()

        extension.await_message('script-already-registered')

        # Let's verify that the script fetched by the background script is the one
        # we expect at this point: it should have two JS files.
        extension.send_message('verify-script')
        extension.await_message('verify-script-done')

        extension.unload()

    def test_09_multiple_extensions_and_scripts(self):
        extension1 = self.make_extension(
            background=JS('''async function background() {
      let scripts = await browser.scripting.getRegisteredContentScripts();

      if (!scripts.length) {
        await browser.scripting.registerContentScripts([
          {
            id: "0",
            js: ["script-1.js"],
            matches: ["http://*/*/file_sample.html"],
            // We should persist this script by default.
          },
          {
            id: "/",
            js: ["script-2.js"],
            matches: ["http://*/*/file_sample.html"],
            persistAcrossSessions: true,
          },
          {
            id: "3",
            js: ["script-3.js"],
            matches: ["http://*/*/file_sample.html"],
            persistAcrossSessions: false,
          },
        ]);
        browser.test.sendMessage("scripts-registered");
        return;
      }

      browser.test.assertEq(2, scripts.length, "expected 2 registered scripts");
      browser.test.sendMessage("scripts-already-registered");
    }'''),
            files={'script-1.js': '', 'script-2.js': '', 'script-3.js': ''})

        extension2 = self.make_extension(
            background=JS(r'''async function background() {
      let scripts = await browser.scripting.getRegisteredContentScripts();

      if (!scripts.length) {
        await browser.scripting.registerContentScripts([
          {
            id: "1",
            js: ["script-1.js"],
            matches: ["http://*/*/file_sample.html"],
            // We should persist this script by default.
          },
          {
            id: "2",
            js: ["script-2.js"],
            matches: ["http://*/*/file_sample.html"],
            persistAcrossSessions: false,
          },
          {
            id: "\uFFFD 🍕 Boö",
            js: ["script-3.js"],
            matches: ["http://*/*/file_sample.html"],
            persistAcrossSessions: true,
          },
        ]);
        browser.test.sendMessage("scripts-registered");
        return;
      }

      browser.test.assertEq(2, scripts.length, "expected 2 registered scripts");
      browser.test.assertEq(
        JSON.stringify(["script-1.js"]),
        JSON.stringify(scripts[0].js),
        "expected a single 'script-1.js' js file"
      );
      browser.test.assertEq(
        "\uFFFD 🍕 Boö",
        scripts[1].id,
        "expected correct ID"
      );
      browser.test.sendMessage("scripts-already-registered");
    }'''),
            files={'script-1.js': '', 'script-2.js': '', 'script-3.js': ''})

        extension1.startup()
        extension1.await_message('scripts-registered')

        # The browser restarts with both, and installs the first again.
        extension2.startup()
        extension1.await_message('scripts-registered')
        extension2.await_message('scripts-registered')

        self.restart_from_profile()

        extension1.await_message('scripts-already-registered')
        extension2.await_message('scripts-already-registered')

        extension1.unload()
        extension2.unload()
