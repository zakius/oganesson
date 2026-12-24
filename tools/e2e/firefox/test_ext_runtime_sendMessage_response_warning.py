"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_runtime_sendMessage_response_warning.js
and toolkit/components/extensions/test/mochitest/test_ext_runtime_sendMessage_response_warning.html.

The add-ons' code is Firefox's. The console is read from the browser's log."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_mochitest import HTML, PAGES
from harness import wait_for

PAGE = '<!DOCTYPE html><meta charset="utf-8"><script src="page.js"></script>'
SEND = JS('''async () => {
        await browser.runtime.sendMessage("ping");
        browser.test.notifyPass("message-sent-to-listener");
      }''')
SEND_AND_CHECK = JS('''async () => {
        let response = await browser.runtime.sendMessage("ping");
        browser.test.assertEq(
          "Hi from listener",
          response,
          "sendResponse's response reaches the caller"
        );
        browser.test.notifyPass("message-sent-to-listener");
      }''')
BEFORE_PROMISE = JS('''function background() {
      browser.runtime.onMessage.addListener(
        async (msg, sender, sendResponse) => {
          sendResponse("Hi from listener");
        }
      );
    }''')
AFTER_PROMISE = JS('''function background() {
      browser.runtime.onMessage.addListener(
        async (msg, sender, sendResponse) => {
          await Promise.resolve();
          sendResponse("Hi from listener");
        }
      );
    }''')
RETURNS_TRUE = JS('''function background() {
      browser.runtime.onMessage.addListener((msg, sender, sendResponse) => {
        setTimeout(() => sendResponse("Hi from listener"), 0);
        return true;
      });
    }''')
CONTENT_BACKGROUND = JS('''function background() {
      browser.runtime.onMessage.addListener(async (msg, sender) => {
        browser.test.assertEq("ready", msg, "content script is ready");
        let response = await browser.tabs.sendMessage(
          sender.tab.id,
          "pinging content script"
        );
        browser.test.assertEq(
          undefined,
          response,
          "sendResponse() from content script listener is ignored when that listener returns a Promise"
        );
        browser.test.sendMessage("done");
      });
    }''')
CONTENT_SCRIPT = JS('''function contentScript() {
        browser.runtime.onMessage.addListener(
          async (msg, sender, sendResponse) => {
            sendResponse("Hi from content script");
          }
        );
        browser.runtime.sendMessage("ready");
      }''')


class SendMessageResponseWarningTest(FirefoxTest):

    hosts = ('mochi.test',)
    routes = {'/tests/file_sample.html': (200, HTML, PAGES['file_sample.html'].encode())}

    def warnings(self, extension):
        """How often the console has the warning for `extension`."""
        gecko_id = extension.manifest['browser_specific_settings']['gecko']['id']
        log = self.browser.log_path.read_text(errors='replace')
        return log.count('sendResponse() has no effect because the runtime.onMessage handler '
                         f'has already returned a Promise. (extension: {gecko_id})')

    def send_from_page(self, background, script):
        extension = self.load_extension(background=background,
                                        files={'page.html': PAGE, 'page.js': script})
        extension.startup()
        page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        extension.await_finish('message-sent-to-listener')
        self.browser.close_target(page)
        return extension

    def test_01_emit_warning_before_promise_returns(self):
        extension = self.send_from_page(BEFORE_PROMISE, SEND)
        wait_for(lambda: self.warnings(extension) == 1, what='the warning')
        extension.unload()

    def test_02_emit_warning_after_promise_returns(self):
        extension = self.send_from_page(AFTER_PROMISE, SEND)
        wait_for(lambda: self.warnings(extension) == 1, what='the warning')
        extension.unload()

    def test_03_send_response_not_ignored_and_no_warning_logged(self):
        extension = self.send_from_page(RETURNS_TRUE, SEND_AND_CHECK)
        self.is_(self.warnings(extension), 0,
                 'No sendResponse warning logged when the listener correctly uses return true '
                 'without async')
        extension.unload()

    def test_04_content_script_sendResponse_warning(self):
        extension = self.load_extension(
            background=CONTENT_BACKGROUND,
            manifest={'content_scripts': [{
                'matches': ['*://mochi.test/*/file_sample.html'],
                'js': ['content_script.js'],
            }]},
            files={'content_script.js': CONTENT_SCRIPT})
        extension.startup()
        page = self.open_tab('http://mochi.test:8888/tests/file_sample.html')
        extension.await_message('done')
        wait_for(lambda: self.warnings(extension) == 1, what='the warning')
        self.browser.close_target(page)
        extension.unload()
