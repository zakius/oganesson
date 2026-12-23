"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_management_uninstall_self.js.

The add-ons' code is Firefox's, as it is. AddonManager.getAddonByID() is
chrome.management's add-on, read in chrome://extensions. Firefox's test answers
a mock of the prompt; here the user clicks Remove or Cancel in the browser's
own. This browser shows it only after a user gesture, which Firefox doesn't
ask for, so the message that starts it comes with one.

Left out: the words of Firefox's prompt, which stay Chromium's, and
flush-cache-entry, Gecko's cache of .xpi files.
"""

import json

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

ID = 'uninstall_self_test@tests.mozilla.com'
MANIFEST = {
    'browser_specific_settings': {
        'gecko': {
            'id': ID,
        },
    },
    'name': 'test extension name',
    'version': '1.0',
}


class ManagementUninstallSelfTest(FirefoxTest):

    def is_installed(self, extension):
        """getAddonByID() isn't null."""
        page = self.open_tab('chrome://extensions')
        try:
            return page.eval('chrome.management.getAll().then(all => all.some('
                             f'e => e.id === {json.dumps(extension.id)}))')
        finally:
            self.browser.close_target(page)

    def wait_for_uninstalled(self, extension):
        """waitForUninstalled(). The add-on removed itself, so the test's end
        doesn't."""
        wait_for(lambda: not self.is_installed(extension), interval=0.5,
                 what='the add-on to remove itself')
        extension.state = 'unloaded'
        self.extensions.remove(extension)
        self.unloaded.append(extension)

    def ask_and_answer(self, extension, button):
        """The add-on asks to be removed, with a user gesture, and the user
        clicks `button`, which ignores clicks for a moment after it shows."""
        page = self.browser.extension_background(extension.id)
        try:
            page.eval('void __fxtestDeliver(["uninstall"])')
        finally:
            page.close()
        self.browser.wait_view('MdTextButton', Text=button)

        def answered():
            buttons = [view for view in self.browser.views('MdTextButton', Text=button)
                       if view.visible]
            if buttons:
                self.browser.click_view(buttons[0])
            return not buttons
        wait_for(answered, interval=0.5, what='the prompt to close')

    def load(self, background):
        extension = self.load_extension(manifest=MANIFEST, background=background,
                                        use_addon_manager='temporary')
        extension.startup()
        self.is_(self.is_installed(extension), True, 'Add-on is installed')
        return extension

    def test_01_management_uninstall_no_prompt(self):
        extension = self.load(JS('''function background() {
    browser.test.onMessage.addListener(() => {
      browser.management.uninstallSelf();
    });
  }'''))
        extension.send_message('uninstall')
        self.wait_for_uninstalled(extension)

    def test_02_management_uninstall_prompt_uninstall(self):
        extension = self.load(JS('''function background() {
    browser.test.onMessage.addListener(() => {
      browser.management.uninstallSelf({ showConfirmDialog: true });
    });
  }'''))
        self.ask_and_answer(extension, 'Remove')
        self.wait_for_uninstalled(extension)

    def test_03_management_uninstall_prompt_keep(self):
        extension = self.load(JS('''function background() {
    browser.test.onMessage.addListener(async () => {
      await browser.test.assertRejects(
        browser.management.uninstallSelf({ showConfirmDialog: true }),
        "User cancelled uninstall of extension",
        "Expected rejection when user declines uninstall"
      );

      browser.test.sendMessage("uninstall-rejected");
    });
  }'''))
        self.ask_and_answer(extension, 'Cancel')
        extension.await_message('uninstall-rejected')
        self.is_(self.is_installed(extension), True, 'Add-on remains installed')
        extension.unload()
