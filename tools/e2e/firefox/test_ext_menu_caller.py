"""Port of Firefox's
browser/components/extensions/test/xpcshell/test_ext_menu_caller.js.

Read the error and stack in chrome://extensions. Arm error collection
before creating either item. V8 has no Error.fileName, so take the script
URL from document.currentScript and compare the console's native scheme.
The duplicate call stays on line 9 of the background function."""

from extension_test_utils import JS, FirefoxTest
from harness import wait_for


class MenuCallerTest(FirefoxTest):

    def test_create_menu_ext_error(self):
        extension = self.load_extension(
            manifest={'permissions': ['menus']},
            background=JS('''async function () {
      const fileName = document.currentScript.src; await new Promise(resolve => browser.test.onMessage.addListener(resolve));
      browser.menus.create({
        id: "muted-tab",
        title: "open link with Menu 1",
        contexts: ["link"],
      });
      await new Promise(resolve => {
        browser.menus.create(
          {
            id: "muted-tab",
            title: "open link with Menu 2",
            contexts: ["link"],
          },
          resolve
        );
      });
      browser.test.sendMessage("fileName", fileName);
    }'''))
        extension.startup()
        self.browser.extension_info(extension.id, collect_errors=True)
        extension.send_message('start')
        filename = extension.await_message('fileName').replace('moz-extension:', 'chrome-extension:')

        def errors():
            reports = self.browser.extension_info(extension.id)['runtimeErrors']
            return [report for report in reports if 'Unchecked runtime.lastError' in report['message']]

        report = wait_for(errors, timeout=5, what='unchecked lastError in chrome://extensions')[0]
        self.is_(report['message'], 'Unchecked runtime.lastError: ID already exists: muted-tab', 'Message')
        self.is_(report['source'], filename, 'Message source')
        self.assertTrue(report['stackTrace'], 'Expected the caller stack')
        frame = report['stackTrace'][0]
        self.is_(frame['url'], filename, 'Frame source')
        self.is_(frame['lineNumber'], 9, 'Frame line')
        self.is_(frame['columnNumber'], 23, 'Frame column')
        extension.unload()
