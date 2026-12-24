"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_commands_execute_browser_action.js.

The add-on's code is Firefox's, as it is. EventUtils.synthesizeKey() is a real
key press in the browser window, which gets the focus first. "In the hamburger
menu" is an add-on whose button isn't pinned to the toolbar, and otherwise the
button is pinned.

Left out: test_fallback_to_execute_browser_action_in_mv3. It checks that the
shortcut a user gave _execute_browser_action goes to _execute_action when the
add-on moves to Manifest V3, through the file of Firefox's settings store.
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_browserAction, head_pageAction


class CommandsExecuteBrowserActionTest(FirefoxTest):

    def execute_browser_action(self, with_popup=False, expected_command=None,
                               manifest_version=2, pinned=True):
        """testExecuteBrowserActionWithOptions()."""
        browser_action = 'action' if manifest_version > 2 else 'browser_action'
        browser_action_key = 'a' if manifest_version > 2 else 'j'

        # We accept any command in the manifest, so here we add commands for
        # both V2 and V3, but only the command that matches the manifest version
        # should ever work.
        manifest = {
            'manifest_version': manifest_version,
            'commands': {
                '_execute_browser_action': {
                    'suggested_key': {
                        'default': 'Alt+Shift+J',
                    },
                },
                '_execute_action': {
                    'suggested_key': {
                        'default': 'Alt+Shift+A',
                    },
                },
            },
            browser_action: {
                'browser_style': True,
            },
        }
        files = {}
        if with_popup:
            manifest[browser_action]['default_popup'] = 'popup.html'
            files = {
                'popup.html': """
        <!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
            <script src="popup.js"></script>
          </head>
        </html>
      """,
                'popup.js': JS('''function () {
        browser.runtime.sendMessage("from-browser-action-popup");
      }'''),
            }

        extension = self.load_extension(manifest=manifest, files=files, background=JS('''() => {
    let manifest = browser.runtime.getManifest();
    let { manifest_version } = manifest;
    const action = manifest_version < 3 ? "browserAction" : "action";

    browser.test.onMessage.addListener((message, options) => {
      browser.commands.onCommand.addListener(commandName => {
        if (
          ["_execute_browser_action", "_execute_action"].includes(commandName)
        ) {
          browser.test.assertEq(
            commandName,
            options.expectedCommand,
            `The onCommand listener fired for ${commandName}.`
          );
          browser[action].openPopup();
        }
      });

      if (!options.expectedCommand) {
        browser[action].onClicked.addListener(() => {
          if (options.withPopup) {
            browser.test.fail(
              "The onClick listener should never fire if the browserAction has a popup."
            );
            browser.test.notifyFail("execute-browser-action-on-clicked-fired");
          } else {
            browser.test.notifyPass("execute-browser-action-on-clicked-fired");
          }
        });
      }

      browser.runtime.onMessage.addListener(msg => {
        if (msg == "from-browser-action-popup") {
          browser.test.notifyPass("execute-browser-action-popup-opened");
        }
      });

      browser.test.sendMessage("send-keys");
    });
  }'''))
        extension.on_message('send-keys',
                             lambda *_: self.browser.key(f'alt+shift+{browser_action_key}'))

        extension.startup()
        head.pin_to_toolbar(self, extension, pinned)

        options = {'withPopup': with_popup}
        if expected_command:
            options['expectedCommand'] = expected_command
        extension.send_message('options', options)

        if with_popup:
            extension.await_finish('execute-browser-action-popup-opened')
            head_pageAction.wait_popup_shown(self)
            head_browserAction.close_browser_action(self, extension)
        else:
            extension.await_finish('execute-browser-action-on-clicked-fired')
        extension.unload()

    def test_01_execute_browser_action_with_popup(self):
        self.execute_browser_action(with_popup=True)

    def test_02_execute_browser_action_without_popup(self):
        self.execute_browser_action()

    def test_03_execute_browser_action_command(self):
        self.execute_browser_action(with_popup=True, expected_command='_execute_browser_action')

    def test_04_execute_action_with_popup(self):
        self.execute_browser_action(with_popup=True, manifest_version=3)

    def test_05_execute_action_without_popup(self):
        self.execute_browser_action(manifest_version=3)

    def test_06_execute_action_command(self):
        self.execute_browser_action(with_popup=True, expected_command='_execute_action')

    def test_07_execute_browser_action_in_hamburger_menu_with_popup(self):
        self.execute_browser_action(with_popup=True, pinned=False)

    def test_08_execute_browser_action_in_hamburger_menu_without_popup(self):
        self.execute_browser_action(pinned=False)
