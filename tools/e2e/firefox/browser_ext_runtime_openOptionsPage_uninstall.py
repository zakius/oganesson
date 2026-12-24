"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_runtime_openOptionsPage_uninstall.js.

The add-on's code is Firefox's. The page that shows the options is
chrome://extensions, where Firefox has about:addons."""

from extension_test_utils import JS, FirefoxTest

OPTIONS_HTML = '''<!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
            <script src="options.js" type="text/javascript"></script>
          </head>
        </html>'''

OPTIONS_SCRIPT = JS(r'''function () {
        browser.runtime.sendMessage("options.html");
        browser.runtime.onMessage.addListener((msg, sender, respond) => {
          if (msg == "ping") {
            respond("pong");
          }
        });
      }''')

BACKGROUND = JS(r'''async function () {
      let _optionsPromise;
      let awaitOptions = () => {
        browser.test.assertFalse(
          _optionsPromise,
          "Should not be awaiting options already"
        );

        return new Promise(resolve => {
          _optionsPromise = { resolve };
        });
      };

      browser.runtime.onMessage.addListener((msg, sender) => {
        if (msg == "options.html") {
          if (_optionsPromise) {
            _optionsPromise.resolve(sender.tab);
            _optionsPromise = null;
          } else {
            browser.test.fail("Saw unexpected options page load");
          }
        }
      });

      try {
        let [firstTab] = await browser.tabs.query({
          currentWindow: true,
          active: true,
        });

        browser.test.log("Open options page. Expect fresh load.");
        let [, tab] = await Promise.all([
          browser.runtime.openOptionsPage(),
          awaitOptions(),
        ]);

        browser.test.assertTrue(
          tab.url.startsWith("chrome://extensions/"),
          "Tab contains AddonManager"
        );
        browser.test.assertTrue(tab.active, "Tab is active");
        browser.test.assertTrue(tab.id != firstTab.id, "Tab is a new tab");

        browser.test.sendMessage("options-ui-open");
      } catch (error) {
        browser.test.fail(`Error: ${error} :: ${error.stack}`);
      }
    }''')


class RuntimeOpenOptionsPageUninstallTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>example</title>')}

    def test_01_inline_options_uninstall(self):
        tab = self.open_tab('http://example.com/')

        extension = self.load_extension(
            use_addon_manager='temporary',
            manifest={
                'permissions': ['tabs'],
                'browser_specific_settings': {
                    'gecko': {'id': 'inline_options_uninstall@tests.mozilla.org'},
                },
                'options_ui': {
                    'page': 'options.html',
                },
            },
            files={
                'options.html': OPTIONS_HTML,
                'options.js': OPTIONS_SCRIPT,
            },
            background=BACKGROUND)
        extension.startup()

        extension.await_message('options-ui-open')
        manager = self.browser.page('chrome://extensions/')
        extension.unload()

        self.is_(manager.eval('document.visibilityState'), 'visible',
                 'Add-on manager tab should still be open')

        self.browser.close_target(manager)
        self.browser.close_target(tab)
