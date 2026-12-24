"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_extension_getViews.html.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS
from firefox import head_browserAction
from firefox.head_mochitest import MochitestTest

GENERIC_CHECKER = JS(r'''function genericChecker() {
  const params = new URLSearchParams(window.location.search);
  const kind = params.get("kind");
  const createdTabIds = [];

  browser.test.onMessage.addListener(async msg => {
    if (msg == `${kind}-test-get-views`) {
      try {
        let result = browser.extension.getViews({});
        browser.test.assertEq(3, result.length, "Expect 3 extension views to be found");

        result = browser.extension.getViews({ type: "tab" });
        browser.test.assertEq(1, result.length, "Expect 1 tab extension view to be found");

        result = browser.extension.getViews({ type: "popup" });
        browser.test.assertEq(1, result.length, "Expect 1 popup extension view to be found");

        browser.test.sendMessage(`${msg}:done`);
      } catch (err) {
        browser.test.fail(`browser.extension.getViews exception: ${err}`);
        browser.test.sendMessage(`${msg}:done`);
      }
    } else if (msg == `${kind}-open-tab`) {
      const tab = await browser.tabs.create({ url: "/page.html?kind=tab" });
      createdTabIds.push(tab.id);
    } else if (msg == `${kind}-close-tabs`) {
      await browser.tabs.remove(createdTabIds);
      browser.test.sendMessage(`${msg}:done`);
    }
  });

  browser.test.log(`${kind} extension page loaded`);
  browser.test.sendMessage(`${kind}-loaded`);
}''')

PAGE_HTML = '''
      <!DOCTYPE html>
      <html>
      <head><meta charset="utf-8"></head>
      <body>
      <script src="page.js"></script>
      </body>
      </html>
      '''


class ExtensionGetViewsMochitest(MochitestTest):

    def test_01_runtime_getContexts(self):
        extension = self.load_extension(
            use_addon_manager='temporary',
            incognito_override='spanning',
            manifest={
                'manifest_version': 3,
                'browser_specific_settings': {'gecko': {'id': 'runtime-getContexts@mochitest'}},

                'action': {
                    'default_popup': 'page.html?kind=action',
                    'default_area': 'navbar',
                },

                'background': {
                    'page': 'page.html?kind=background',
                },
            },
            files={
                'page.html': PAGE_HTML,
                'page.js': GENERIC_CHECKER,
            })

        extension.startup()
        extension.await_message('background-loaded')

        extension.send_message('background-open-tab')
        extension.await_message('tab-loaded')

        tab = self.browser.page(f'chrome-extension://{extension.id}/page.html?kind=tab')
        self.click_browser_action(extension, tab)
        extension.await_message('action-loaded')

        extension.send_message('background-test-get-views')
        extension.await_message('background-test-get-views:done')

        # Close popup window.
        head_browserAction.close_browser_action(self, extension)

        # Close extension page tabs.
        extension.send_message('background-close-tabs')
        extension.await_message('background-close-tabs:done')

        extension.unload()
