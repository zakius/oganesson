"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_reload.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest


class TabsReloadTest(FirefoxTest):

    def test_01_reload(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
            },
            files={
                'tab.js': JS('''function () {
        browser.runtime.sendMessage("tab-loaded");
      }'''),
                'tab.html': '''<head>
          <meta charset="utf-8">
          <script src="tab.js"></script>
        </head>''',
            },
            background=JS('''async function() {
      let tabLoadedCount = 0;

      let tab = await browser.tabs.create({ url: "tab.html", active: true });

      browser.runtime.onMessage.addListener(msg => {
        if (msg == "tab-loaded") {
          tabLoadedCount++;

          if (tabLoadedCount == 1) {
            // Reload the tab once passing no arguments.
            return browser.tabs.reload();
          }

          if (tabLoadedCount == 2) {
            // Reload the tab again with explicit arguments.
            return browser.tabs.reload(tab.id, {
              bypassCache: false,
            });
          }

          if (tabLoadedCount == 3) {
            browser.test.notifyPass("tabs.reload");
          }
        }
      });
    }'''))

        extension.startup()
        extension.await_finish('tabs.reload')
        extension.unload()
