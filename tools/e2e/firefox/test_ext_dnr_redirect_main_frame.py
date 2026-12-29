"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_dnr_redirect_main_frame.js.

The add-on's code is Firefox's, as it is. createHttpServer() is the class's
server. The tab's session history is what DevTools' Page.getNavigationHistory
gives.
"""

from extension_test_utils import JS, FirefoxTest


class DnrRedirectMainFrameTest(FirefoxTest):
    hosts = ('example.com',)

    def test_01_navigate_main_frame(self):
        extension = self.load_extension(
            background=JS('''async function background() {
      await browser.declarativeNetRequest.updateSessionRules({
        addRules: [
          {
            id: 1,
            condition: { urlFilter: "from", resourceTypes: ["main_frame"] },
            action: { type: "redirect", redirect: { extensionPath: "/t.htm" } },
          },
        ],
      });
      browser.test.sendMessage("redirect_setup");
    }'''),
            manifest={
                'manifest_version': 3,
                'permissions': ['declarativeNetRequest'],
                'host_permissions': ['*://example.com/*'],
                'granted_host_permissions': True,
                'web_accessible_resources': [{'resources': ['t.htm'], 'matches': ['*://example.com/*']}],
            },
            # <-- for granted_host_permissions
            files={
                't.htm': '<script src="to.js"></script>',
                'to.js': JS('''() => {
        browser.test.sendMessage("redirect_target_loaded", location.href);
      }'''),
            })
        extension.startup()
        extension.await_message('redirect_setup')
        expected_final_url = f'chrome-extension://{extension.id}/t.htm'
        content_page = self.browser.new_tab('http://example.com/from')
        self.is_(extension.await_message('redirect_target_loaded'),
                 f'moz-extension://{extension.id}/t.htm', 'Page at expected URL')

        # Test should have redirected /from elsewhere.
        self.assertNotIn('/from', self.server.requests)

        # Regression test for bug 1940339 / bug 1826867: we should see the
        # add-on's URL here, and not the underlying file's.
        history = content_page.call('Page.getNavigationHistory')
        self.is_(history['entries'][history['currentIndex']]['url'], expected_final_url, 'SessionHistoryEntry url is correct')
        # Extra sanity check: when extensions trigger redirects, the history is
        # not populated with pre-redirect URLs.
        self.is_(history['currentIndex'], 0, 'No pre-redirect history entries')

        self.browser.close_target(content_page)
        extension.unload()

    def test_redirect_to_runtime_url(self):
        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
                'permissions': ['declarativeNetRequest'],
                'host_permissions': ['*://example.com/*'],
                'granted_host_permissions': True,
                'web_accessible_resources': [{'resources': ['t.htm'], 'matches': ['*://example.com/*']}],
            },
            background=JS('''async function background() {
              const dnr = browser.declarativeNetRequest;
              const url = browser.runtime.getURL("t.htm");
              for (const kind of ["Session", "Dynamic"]) {
                const rule = {
                  id: 1,
                  condition: { urlFilter: "/" + kind, resourceTypes: ["main_frame"] },
                  action: { type: "redirect", redirect: {url} },
                };
                await dnr["update" + kind + "Rules"]({addRules: [rule]});
                const [saved] = await dnr["get" + kind + "Rules"]();
                browser.test.assertEq(url, saved.action.redirect.url);
              }
              browser.test.sendMessage("ready");
            }'''),
            files={'t.htm': '<script src="to.js"></script>',
                   'to.js': 'browser.test.sendMessage("loaded", location.href);'})
        extension.startup()
        extension.await_message('ready')
        for kind in ('Session', 'Dynamic'):
            page = self.browser.new_tab(f'http://example.com/{kind}')
            try:
                self.assertEqual(extension.await_message('loaded'),
                                 f'moz-extension://{extension.id}/t.htm')
                self.assertNotIn('/' + kind, self.server.requests)
            finally:
                self.browser.close_target(page)
        extension.unload()
