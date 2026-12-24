"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_update_url.js.

The add-ons' code is Firefox's, as it is. SessionStore's history of the tab is
its DevTools history here (Page.getNavigationHistory). The second task's tab
is in the browser's window, not in a new one."""

from extension_test_utils import JS
from firefox import head, head_tab_pages


class TabsUpdateUrlTest(head.HttpsTest):
    hosts = ('example.net',)
    routes = head_tab_pages.ROUTES
    https_routes = {path: head_tab_pages.ROUTES['/'] for path in ('/', '/1/', '/2/')}

    def tabs_update_url(self, existent_tab_url, tabs_update_url, is_error_expected):
        """testTabsUpdateURL()."""
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
            },
            files={
                'tab.html': '''<!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
          </head>
          <body>
            <h1>tab page</h1>
          </body>
        </html>''',
            },
            background=JS('''function () {
      browser.test.sendMessage("ready", browser.runtime.getURL("tab.html"));

      browser.test.onMessage.addListener(
        async (msg, tabsUpdateURL, isErrorExpected) => {
          let tabs = await browser.tabs.query({ lastFocusedWindow: true });

          try {
            let tab = await browser.tabs.update(tabs[1].id, {
              url: tabsUpdateURL,
            });

            browser.test.assertFalse(
              isErrorExpected,
              `tabs.update with URL ${tabsUpdateURL} should be rejected`
            );
            browser.test.assertTrue(
              tab,
              "on success the tab should be defined"
            );
          } catch (error) {
            browser.test.assertTrue(
              isErrorExpected,
              `tabs.update with URL ${tabsUpdateURL} should not be rejected`
            );
            browser.test.assertTrue(
              /^Illegal URL/.test(error.message),
              "tabs.update should be rejected with the expected error message"
            );
          }

          browser.test.sendMessage("done");
        }
      );
    }'''))

        extension.startup()

        extension_tab_url = extension.await_message('ready')

        if tabs_update_url == 'self':
            tabs_update_url = extension_tab_url

        tab1 = self.open_tab(existent_tab_url)

        extension.send_message('start', tabs_update_url, is_error_expected)
        extension.await_message('done')

        self.browser.close_target(tab1)
        extension.unload()

    def test_01_tabs_update_url(self):
        # Start testing tabs.update on javascript URLs

        data_url_page = '''data:text/html,
    <!DOCTYPE html>
    <html>
      <head>
        <meta charset="utf-8">
      </head>
      <body>
        <h1>data url page</h1>
      </body>
    </html>'''

        check_list = [
            ('http://example.net', False),
            ('self', False),
            ('about:addons', True),
            ("javascript:console.log('tabs.update execute javascript')", True),
            (data_url_page, True),
        ]

        for tabs_update_url, is_error_expected in check_list:
            with self.subTest(tabs_update_url):
                self.tabs_update_url('about:blank', tabs_update_url, is_error_expected)

    def test_02_update_reload(self):
        url = 'https://example.com/'

        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
            },
            background=JS('''function() {
      browser.test.onMessage.addListener(async (cmd, ...args) => {
        const result = await browser.tabs[cmd](...args);
        browser.test.sendMessage("result", result);
      });

      const filter = {
        properties: ["status"],
      };

      browser.tabs.onUpdated.addListener((tabId, changeInfo) => {
        if (changeInfo.status === "complete") {
          browser.test.sendMessage("historyAdded");
        }
      }, filter);
    }'''))

        tab = self.open_tab(url)

        def tab_history():
            return [entry['url'] for entry in tab.call('Page.getNavigationHistory')['entries']]

        extension.startup()
        extension.send_message('query', {'url': url})
        tabs = extension.await_message('result')
        tab_id = tabs[0]['id']

        self.assertEqual(tab_history(), [url], 'Tab history contains the expected entry: URL.')

        extension.send_message('update', tab_id, {'url': f'{url}1/'})
        extension.await_message('result')
        extension.await_message('historyAdded')

        self.assertEqual(tab_history(), [url, f'{url}1/'],
                         f'Tab history contains the expected entry: {url}1/.')

        extension.send_message('update', tab_id, {
            'url': f'{url}2/',
            'loadReplace': True,
        })
        extension.await_message('result')
        extension.await_message('historyAdded')

        self.assertEqual(tab_history(), [url, f'{url}2/'],
                         f'Tab history contains the expected entry: {url}2/.')

        extension.unload()
        self.browser.close_target(tab)
