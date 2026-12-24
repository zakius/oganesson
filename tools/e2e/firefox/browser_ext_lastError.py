"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_lastError.js.

The add-on's code is Firefox's, as it is. This browser writes an unchecked
lastError as "Unchecked runtime.lastError: <message>" where Firefox writes
"Unchecked lastError value: Error: <message>"; the port reads the browser's log
for it, as SimpleTest.monitorConsole() reads Firefox's console."""

import json

from extension_test_utils import JS, FirefoxTest

BACKGROUND = r'''function background(options) {
  browser.runtime.sendMessage(result => {
    browser.test.assertEq(undefined, result, "Argument value");
    if (options.checkLastError) {
      browser.test.assertEq(
        "runtime.sendMessage's message argument is missing",
        browser.runtime.lastError?.message,
        "lastError value"
      );
    }
    browser.test.sendMessage("done");
  });
}'''

UNCHECKED = "Unchecked runtime.lastError: runtime.sendMessage's message argument is missing"


class LastErrorTest(FirefoxTest):

    def send_message(self, options):
        """The console messages about lastError while the add-on ran."""
        offset = self.browser.log_path.stat().st_size
        extension = self.load_extension(background=JS(BACKGROUND, json.dumps(options)))

        extension.startup()

        extension.await_message('done')

        # The background's reports up to here are in the log, and so is what
        # the console got before them.
        extension.unload()
        with open(self.browser.log_path, errors='replace') as log:
            log.seek(offset)
            return [line for line in log if 'message argument is missing' in line
                    and '__fxtest__' not in line]

    def test_01_lastError(self):
        # Check that we have no unexpected console messages when lastError is
        # checked.
        self.is_(self.send_message({'checkLastError': True}), [], 'no console message')

        # Check that we do have a console message when lastError is not checked.
        logged = self.send_message({})
        self.check(any(UNCHECKED in line for line in logged),
                   f'a console message about the unchecked lastError: {logged}')
