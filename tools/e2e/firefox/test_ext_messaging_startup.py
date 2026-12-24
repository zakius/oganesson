"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_messaging_startup.js.

The add-ons' code is Firefox's, as it is. Firefox's test holds the background
back until the message has been sent; here the browser starts with the website
open, and the add-on's own page opens as soon as the browser runs, so the
message comes about as early as it can. oganesson's
FirefoxBackgroundWaitTest has a background that is surely late."""

from extension_test_utils import JS, FirefoxTest

PAGE_HTML = '<!DOCTYPE html><meta charset="utf-8"><script src="script.js"></script>'

URL = 'http://example.com/data/file_sample.html'

MESSAGE_SCRIPT = JS(r'''function script() {
    browser.runtime.sendMessage("ping").then(reply => {
      browser.test.assertEq(
        reply,
        "pong",
        "Extension page received pong reply"
      );
      browser.test.notifyPass("messaging-test");
    });
  }''')

MESSAGE_BACKGROUND = JS(r'''async function background() {
    browser.runtime.onMessage.addListener(msg => {
      browser.test.assertEq(
        msg,
        "ping",
        "Background page received ping message"
      );
      return Promise.resolve("pong");
    });

    // addListener() returns right away but make a round trip to the
    // main process to ensure the persistent onMessage listener is recorded.
    await browser.runtime.getBrowserInfo();
    browser.test.sendMessage("bg-ran");
  }''')

CONNECT_SCRIPT = JS(r'''function script() {
    let port = browser.runtime.connect();
    port.onMessage.addListener(msg => {
      browser.test.assertEq(msg, "pong", "Extension page received pong reply");
      browser.test.notifyPass("messaging-test");
    });
    port.postMessage("ping");
  }''')

CONNECT_BACKGROUND = JS(r'''async function background() {
    browser.runtime.onConnect.addListener(port => {
      port.onMessage.addListener(msg => {
        browser.test.assertEq(
          msg,
          "ping",
          "Background page received ping message"
        );
        port.postMessage("pong");
      });
    });

    // addListener() returns right away but make a round trip to the
    // main process to ensure the persistent onMessage listener is recorded.
    await browser.runtime.getBrowserInfo();
    browser.test.sendMessage("bg-ran");
  }''')

OTHER_BACKGROUND = JS(r'''async function () {
      browser.runtime.onMessage.addListener(() => {
        browser.test.notifyPass("startup");
      });

      // addListener() returns right away but make a round trip to the
      // main process to ensure the persistent onMessage listener is recorded.
      await browser.runtime.getBrowserInfo();
      browser.test.sendMessage("bg-ran");
    }''')

OTHER_SCRIPT = JS(r'''function () {
        browser.runtime.sendMessage("ping");
      }''')


class MessagingStartupTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/data/file_sample.html':
              (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>sample</title>')}

    def run_test(self, background, script):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'content_scripts': [
                    {
                        'matches': ['http://example.com/*'],
                        'js': ['script.js'],
                    },
                ],
            },
            files={
                'page.html': PAGE_HTML,
                'script.js': script,
            },
            background=background)

        extension.startup()
        extension.await_message('bg-ran')

        # Test wakeup from an extension page
        self.restart_browser()
        page = self.browser.new_tab(f'chrome-extension://{extension.id}/page.html')
        extension.await_message('bg-ran')
        extension.await_finish('messaging-test')
        self.browser.close_target(page)

        # Test wakeup from a content script
        self.restart_browser(URL)
        extension.await_message('bg-ran')
        extension.await_finish('messaging-test')

        extension.unload()

    def test_01_onMessage(self):
        self.run_test(MESSAGE_BACKGROUND, MESSAGE_SCRIPT)

    def test_02_onConnect(self):
        self.run_test(CONNECT_BACKGROUND, CONNECT_SCRIPT)

    # Test that messaging works if the background page is started before
    # any messages are exchanged.  (See bug 1467136 for an example of how
    # this broke at one point).
    def test_03_other_startup(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            background=OTHER_BACKGROUND,
            files={
                'page.html': PAGE_HTML,
                'script.js': OTHER_SCRIPT,
            })

        extension.startup()
        extension.await_message('bg-ran')

        self.restart_browser()
        extension.await_message('bg-ran')

        # Now that the background page is fully started, load a new page that
        # sends a message to the background page.
        page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        extension.await_finish('startup')

        self.browser.close_target(page)
        extension.unload()
