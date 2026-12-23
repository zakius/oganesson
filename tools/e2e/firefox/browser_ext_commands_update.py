"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_commands_update.js.

The add-ons' code is Firefox's, but for two shortcuts that are the browser's
own here, which an add-on can't take: Ctrl+Shift+I is Ctrl+Shift+U, and
Ctrl+Shift+M is Ctrl+Shift+Y. Gecko's <key> elements, which
checkKey() and checkNumericKey() read, and its ExtensionSettingsStore are Gecko
internals: here check_key() reads the command that the browser has, which
commands.getAll() returns, through DevTools. The number pad's <key> is left out
with them. What Firefox's test writes into the store (a shortcut that the
add-on set before it is disabled) the add-on sets itself; a description
stored without a shortcut comes from an update of the description alone; and
a stored command that the manifest doesn't have, which only the store can
hold, is left out. `EventUtils.synthesizeKey()` is a real key press in the
browser window. A temporary add-on loaded again with the same Gecko ID
updates the first, as updatedExtension does.

Left out: updateSidebarCommand(), which Firefox skips with its new sidebar
(sidebar.revamp), as it needs the old one's switcher menu.
"""

from firefox import head
from extension_test_utils import JS, FirefoxTest
from harness import wait_for


def foo_manifest(shortcut):
    return {
        'version': '1.0',
        'browser_specific_settings': {'gecko': {'id': 'commands@mochi.test'}},
        'commands': {
            'foo': {
                'suggested_key': {
                    'default': shortcut,
                },
                'description': 'The foo command',
            },
        },
    }


class CommandsUpdateTest(FirefoxTest):

    def commands(self, extension):
        """What browser.commands.getAll() gives the add-on: its commands, by
        name."""
        background = self.browser.extension_background(extension.id)
        try:
            return background.eval(
                'browser.commands.getAll().then(all => '
                'Object.fromEntries(all.map(c => [c.name, c])))', gesture=False)
        finally:
            background.close()

    def check_key(self, extension, shortcut):
        """checkKey() and checkNumericKey()."""
        commands = self.commands(extension)
        self.is_(list(commands), ['foo'], 'There is 1 command')
        self.is_(commands['foo']['shortcut'], shortcut, 'The key is correct')

    def test_01_update_defined_command(self):
        extension = self.load_extension(
            manifest=foo_manifest('Ctrl+Shift+U'),
            background=JS('''function background() {
      browser.test.onMessage.addListener(async (msg, data) => {
        if (msg == "update") {
          await browser.commands.update(data);
          return browser.test.sendMessage("updateDone");
        } else if (msg == "reset") {
          await browser.commands.reset(data);
          return browser.test.sendMessage("resetDone");
        } else if (msg != "run") {
          return;
        }
        // Test initial manifest command.
        let commands = await browser.commands.getAll();
        browser.test.assertEq(1, commands.length, "There is 1 command");
        let command = commands[0];
        browser.test.assertEq("foo", command.name, "The name is right");
        browser.test.assertEq(
          "The foo command",
          command.description,
          "The description is right"
        );
        browser.test.assertEq(
          "Ctrl+Shift+U",
          command.shortcut,
          "The shortcut is right"
        );

        // Update the shortcut.
        await browser.commands.update({
          name: "foo",
          shortcut: "Ctrl+Shift+L",
        });

        // Test the updated shortcut.
        commands = await browser.commands.getAll();
        browser.test.assertEq(1, commands.length, "There is still 1 command");
        command = commands[0];
        browser.test.assertEq("foo", command.name, "The name is unchanged");
        browser.test.assertEq(
          "The foo command",
          command.description,
          "The description is unchanged"
        );
        browser.test.assertEq(
          "Ctrl+Shift+L",
          command.shortcut,
          "The shortcut is updated"
        );

        // Update the description.
        await browser.commands.update({
          name: "foo",
          description: "The only command",
        });

        // Test the updated shortcut.
        commands = await browser.commands.getAll();
        browser.test.assertEq(1, commands.length, "There is still 1 command");
        command = commands[0];
        browser.test.assertEq("foo", command.name, "The name is unchanged");
        browser.test.assertEq(
          "The only command",
          command.description,
          "The description is updated"
        );
        browser.test.assertEq(
          "Ctrl+Shift+L",
          command.shortcut,
          "The shortcut is unchanged"
        );

        // Clear the shortcut.
        await browser.commands.update({
          name: "foo",
          shortcut: "",
        });
        commands = await browser.commands.getAll();
        browser.test.assertEq(1, commands.length, "There is still 1 command");
        command = commands[0];
        browser.test.assertEq("foo", command.name, "The name is unchanged");
        browser.test.assertEq(
          "The only command",
          command.description,
          "The description is unchanged"
        );
        browser.test.assertEq("", command.shortcut, "The shortcut is empty");

        // Update the description and shortcut.
        await browser.commands.update({
          name: "foo",
          description: "The new command",
          shortcut: "   Alt+  Shift +9",
        });

        // Test the updated shortcut.
        commands = await browser.commands.getAll();
        browser.test.assertEq(1, commands.length, "There is still 1 command");
        command = commands[0];
        browser.test.assertEq("foo", command.name, "The name is unchanged");
        browser.test.assertEq(
          "The new command",
          command.description,
          "The description is updated"
        );
        browser.test.assertEq(
          "Alt+Shift+9",
          command.shortcut,
          "The shortcut is updated"
        );

        // Test a bad shortcut update.
        browser.test.assertThrows(
          () =>
            browser.commands.update({ name: "foo", shortcut: "Ctl+Shift+L" }),
          /Type error for parameter detail .+ primary modifier and a key/,
          "It rejects for a bad shortcut"
        );

        // Try to update a command that doesn't exist.
        await browser.test.assertRejects(
          browser.commands.update({ name: "bar", shortcut: "Ctrl+Shift+L" }),
          'Unknown command "bar"',
          "It rejects for an unknown command"
        );

        browser.test.notifyPass("commands");
      });
      browser.test.sendMessage("ready");
    }'''))

        extension.startup()

        # Check that the <key> is set for the original shortcut.
        self.check_key(extension, 'Ctrl+Shift+U')

        extension.await_message('ready')
        extension.send_message('run')
        extension.await_finish('commands')

        # Check that the <keycode> has been updated.
        self.check_key(extension, 'Alt+Shift+9')
        self.is_(self.commands(extension)['foo']['description'], 'The new command',
                 'The description is stored')

        # Check that the key is updated immediately.
        extension.send_message('update', {'name': 'foo', 'shortcut': 'Ctrl+Shift+Y'})
        extension.await_message('updateDone')
        self.check_key(extension, 'Ctrl+Shift+Y')

        # Ensure all successive updates are stored.
        # Force the command to only have a description saved.
        extension.send_message('reset', 'foo')
        extension.await_message('resetDone')
        extension.send_message('update', {'name': 'foo', 'description': 'description only'})
        extension.await_message('updateDone')
        # This command now only has a description set in storage, also update the shortcut.
        extension.send_message('update', {'name': 'foo', 'shortcut': 'Alt+Shift+9'})
        extension.await_message('updateDone')
        stored = self.commands(extension)['foo']
        self.is_(stored['shortcut'], 'Alt+Shift+9', 'The shortcut is saved correctly')
        self.is_(stored['description'], 'description only', 'The description is saved correctly')

        # Calling browser.commands.reset("foo") should reset to manifest version.
        extension.send_message('reset', 'foo')
        extension.await_message('resetDone')

        self.check_key(extension, 'Ctrl+Shift+U')
        self.is_(self.commands(extension)['foo']['description'], 'The foo command',
                 'The description is the manifest\'s')

        # Check that enable/disable reloads the saved command.
        extension.send_message('update', {'name': 'foo', 'shortcut': 'Alt+Shift+9'})
        extension.await_message('updateDone')
        head.set_enabled(self, extension, False)
        head.set_enabled(self, extension, True)
        extension.await_message('ready')
        self.check_key(extension, 'Alt+Shift+9')

        # Check that an update to a shortcut in the manifest is mapped correctly.
        updated_extension = self.load_extension(
            manifest=foo_manifest('Ctrl+Shift+L'), background=JS('function () {}'))
        updated_extension.startup()

        # Shortcut is unchanged since it was previously updated.
        self.check_key(updated_extension, 'Alt+Shift+9')

        extension.unload()
        updated_extension.unload()

        # Check that ESS is cleaned up on uninstall.
        reinstalled = self.load_extension(
            manifest=foo_manifest('Ctrl+Shift+L'), background=JS('function () {}'))
        reinstalled.startup()
        self.check_key(reinstalled, 'Ctrl+Shift+L')
        self.is_(self.commands(reinstalled)['foo']['description'], 'The foo command',
                 'There are no stored commands after unload')
        reinstalled.unload()

    def test_02_extension_sidebar_shortcuts(self):
        extension = self.load_extension(
            manifest={
                'commands': {
                    '_execute_sidebar_action': {
                        'suggested_key': {
                            'default': 'F1',
                        },
                    },
                },
                'sidebar_action': {
                    'default_panel': 'sidebar.html',
                },
            },
            background=JS('''function background() {
      browser.test.onMessage.addListener(async (msg, data) => {
        if (msg == "updateShortcut") {
          await browser.commands.update(data);
          return browser.test.sendMessage("done");
        }
        throw new Error("Unknown message");
      });
    }'''),
            files={
                'sidebar.html': '''
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"/>
        <script src="sidebar.js"></script>
        </head>
        <body>A Test Sidebar</body>
        </html>
      ''',

                'sidebar.js': JS('''function () {
        window.onload = () => {
          browser.test.sendMessage("sidebar");
        };
      }'''),
            })
        extension.startup()
        # The sidebar panel is shown in the initial window.
        extension.await_message('sidebar')
        head.wait_sidebar(self, extension)

        # The sidebar panel is open by default, so let's just close it.
        self.browser.key('F1')
        wait_for(lambda: not head.sidebar_is_open(self), what='the sidebar to close')

        # Update shortcut.
        extension.send_message('updateShortcut', {
            'name': '_execute_sidebar_action',
            'shortcut': 'F2',
        })
        extension.await_message('done')

        # Re-open the sidebar panel with the new shortcut.
        self.browser.key('F2')
        # The sidebar panel is shown again.
        extension.await_message('sidebar')

        extension.unload()

    def test_03_extended_function_keys(self):
        extension = self.load_extension(
            manifest=foo_manifest('Alt+Shift+F12'),
            background=JS('''function background() {
      browser.test.onMessage.addListener(async (msg, data) => {
        if (msg == "update") {
          await browser.commands.update(data);
          return browser.test.sendMessage("updateDone");
        }
      });
      browser.commands.onCommand.addListener(name =>
        browser.test.sendMessage("oncommand", name)
      );
      browser.test.sendMessage("bgpage:ready");
    }'''))

        extension.startup()
        extension.await_message('bgpage:ready')

        # Sanity check.
        # Verify command listener called on original manifest-assigned shortcut
        self.browser.key('alt+shift+F12')
        self.is_(extension.await_message('oncommand'), 'foo',
                 'Expect onCommand listener call for command foo on Alt+Shift+F12')

        # Update foo command shortcut to be set to Alt+Shift+F19
        extension.send_message('update', {'name': 'foo', 'shortcut': 'Alt+Shift+F19'})
        extension.await_message('updateDone')

        # Verify command listener called on extension-updated shortcut
        self.browser.key('alt+shift+F19')
        self.is_(extension.await_message('oncommand'), 'foo',
                 'Expect onCommand listener call for command foo on Alt+Shift+F19')

        extension.unload()
