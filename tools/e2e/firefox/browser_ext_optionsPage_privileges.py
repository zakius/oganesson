"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_optionsPage_privileges.js.

The add-on's code is Firefox's, as it is. The options page shows in the
chrome://extensions dialog, whose tab is the one that tabs.getCurrent() gives,
as the about:addons tab is in Firefox.
"""

from extension_test_utils import JS, FirefoxTest


class OptionsPagePrivilegesTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>example</title>')}

    def test_tab_options_privileges(self):
        extension = self.load_extension(
            use_addon_manager='temporary',
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'options_privileges@tests.mozilla.org'}},
                'permissions': ['tabs'],
                'options_ui': {
                    'page': 'options.html',
                },
            },
            files={
                'options.html': '''<!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
            <script src="options.js" type="text/javascript"></script>
          </head>
        </html>''',
                'options.js': JS('''async function optionsScript() {
    try {
      let [tab] = await browser.tabs.query({ url: "http://example.com/" });
      browser.test.assertEq(
        "http://example.com/",
        tab.url,
        "Got the expect tab"
      );

      tab = await browser.tabs.getCurrent();
      browser.runtime.sendMessage({ msgName: "removeTab", tab });
    } catch (error) {
      browser.test.log(`Error: ${error} :: ${error.stack}`);
      browser.test.notifyFail("options-ui-privileges");
    }
  }'''),
            },
            background=JS('''function backgroundScript() {
    browser.runtime.onMessage.addListener(async ({ msgName, tab }) => {
      if (msgName == "removeTab") {
        try {
          const [activeTab] = await browser.tabs.query({ active: true });
          browser.test.assertEq(
            tab.id,
            activeTab.id,
            "tabs.getCurrent has got the expected tabId"
          );
          browser.test.assertEq(
            tab.windowId,
            activeTab.windowId,
            "tabs.getCurrent has got the expected windowId"
          );
          await browser.tabs.remove(tab.id);

          browser.test.notifyPass("options-ui-privileges");
        } catch (error) {
          browser.test.log(`Error: ${error} :: ${error.stack}`);
          browser.test.notifyFail("options-ui-privileges");
        }
      }
    });
    browser.runtime.openOptionsPage();
  }'''))

        tab = self.open_tab('http://example.com/')
        extension.startup()
        extension.await_finish('options-ui-privileges')
        extension.unload()
        self.browser.close_target(tab)
