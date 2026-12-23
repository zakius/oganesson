"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_windows_allowScriptsToClose.js.

The add-on's code is Firefox's, as it is. BrowserTestUtils.waitForNewWindow()
and windowClosed() are a second add-on here, which reports each window that
opens and closes. The pref dom.allow_scripts_to_close_windows, which Firefox
turns off, has no equal: this browser never lets every script close its window.

As in every Chromium, a script may close a window whose tab has no history,
so these windows would close without the option too. FirefoxWindowOptionsTest
in test_firefox_add_ons.py closes one after its tab went to another page."""

from extension_test_utils import JS, FirefoxTest

HTML = {'Content-Type': 'text/html'}


class WindowsAllowScriptsToCloseTest(FirefoxTest):
    hosts = ('example.com',)
    # Chromium's HTTPS-Upgrades would try https://example.com/ first.
    prefs = {'https_upgrades': {'policy': {'upgrades_enabled': False}}}
    routes = {'/': (200, HTML, b'<!DOCTYPE html><title>example.com</title>')}

    def test_allowScriptsToClose(self):
        files = {
            'dummy.html': '<meta charset=utf-8><script src=close.js></script>',
            'close.js': JS('''function () {
      window.close();
      if (!window.closed) {
        browser.test.sendMessage("close-failed");
      }
    }'''),
        }
        example = 'http://example.com/'

        extension = self.load_extension(
            files=files,
            background=JS('''function background() {
    browser.test.onMessage.addListener((msg, options) => {
      function listener(_, { status }, { url }) {
        if (status == "complete" && url == options.url) {
          browser.tabs.onUpdated.removeListener(listener);
          browser.tabs.executeScript({ file: "close.js" });
        }
      }
      browser.windows.create(options);
      if (msg === "create+execute") {
        browser.tabs.onUpdated.addListener(listener);
      }
    });
    browser.test.notifyPass();
  }'''),
            manifest={'permissions': ['tabs', example]})
        windows = self.load_extension(background=JS('''function () {
          browser.windows.onCreated.addListener(({id}) => browser.test.sendMessage("opened", id));
          browser.windows.onRemoved.addListener(id => browser.test.sendMessage("closed", id));
        }'''))

        def window_opens_and_closes():
            self.is_(windows.await_message('closed'), windows.await_message('opened'),
                     'script allowed to close the window')

        extension.startup()
        extension.await_finish()
        windows.startup()

        extension.send_message('create', {'url': f'chrome-extension://{extension.id}/dummy.html'})
        window_opens_and_closes()

        extension.send_message('create+execute', {'url': example})
        window_opens_and_closes()

        extension.send_message('create+execute', {'url': example, 'allowScriptsToClose': True})
        window_opens_and_closes()

        windows.unload()
        extension.unload()
