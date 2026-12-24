"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_extension.js.

The add-ons' code is Firefox's, as it is. Firefox's permission for file: URLs
is the switch "Allow access to file URLs" of chrome://extensions here, which
reloads the add-on. Left out: that an add-on has no such permission at first,
since Chromium gives it to one loaded unpacked, as these are; and the checks
with Firefox's preference that turns the permission off."""

import json

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

ALLOWED = JS(r'''async function background() {
    let allowed = await browser.extension.isAllowedIncognitoAccess();

    browser.test.assertEq(true, allowed, "isAllowedIncognitoAccess is true");
    browser.test.notifyPass("isAllowedIncognitoAccess");
  }''')

DENIED = JS(r'''async function background() {
    let allowed = await browser.extension.isAllowedIncognitoAccess();

    browser.test.assertEq(false, allowed, "isAllowedIncognitoAccess is false");
    browser.test.notifyPass("isNotAllowedIncognitoAccess");
  }''')

NOT_INCOGNITO = JS(r'''function background() {
    browser.test.assertEq(
      false,
      browser.extension.inIncognitoContext,
      "inIncognitoContext returned false"
    );
    browser.test.notifyPass("inIncognitoContext");
  }''')

FILE_ACCESS_CHANGES = JS(r'''function background() {
      browser.test.onMessage.addListener(async (msg, expectedValue) => {
        browser.test.assertEq(
          expectedValue,
          await browser.extension.isAllowedFileSchemeAccess(),
          `isAllowedFileSchemeAccess is ${expectedValue} (${msg})`
        );
        browser.test.sendMessage("check_done");
      });
    }''')


class ExtensionTest(FirefoxTest):

    def run_background(self, background, finish, **options):
        extension = self.load_extension(background=background, **options)
        extension.startup()
        extension.await_finish(finish)
        extension.unload()

    def test_01_is_allowed_incognito_access(self):
        self.run_background(ALLOWED, 'isAllowedIncognitoAccess', incognito_override='spanning')

    def test_02_is_denied_incognito_access(self):
        self.run_background(DENIED, 'isNotAllowedIncognitoAccess')

    def test_03_in_incognito_context_false(self):
        self.run_background(NOT_INCOGNITO, 'inIncognitoContext')

    def set_file_access(self, extension, allowed):
        """The switch "Allow access to file URLs"; the add-on starts again."""
        extension.ready = False
        page = self.open_tab('chrome://extensions')
        try:
            wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
            page.eval('chrome.developerPrivate.updateExtensionConfiguration('
                      f'{{extensionId: {json.dumps(extension.id)}, '
                      f'fileAccess: {json.dumps(allowed)}}})')
            self.wait_reports(lambda: extension.ready, 'the background to load again')
        finally:
            self.browser.close_target(page)

    def test_04_is_allowed_file_scheme_access_change_optin(self):
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': '@file_access_opt_in_test'}},
                'permissions': [],
            },
            background=FILE_ACCESS_CHANGES)

        extension.startup()

        # The switch is on for an unpacked add-on: off first.
        self.set_file_access(extension, False)
        extension.send_message('without file access', False)
        extension.await_message('check_done')

        self.set_file_access(extension, True)
        extension.send_message('with file access granted', True)
        extension.await_message('check_done')

        self.set_file_access(extension, False)
        extension.send_message('after file access revoked', False)
        extension.await_message('check_done')

        extension.unload()
