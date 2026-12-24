"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_tabs_query_popup.html.

The add-on's code is Firefox's, up to its first query in the popup. Left out:
the queries after the popup opens a tab and after it closes that tab, as a
popup here closes when another tab becomes the active one, as in Chromium. The
test closes the add-on's tab itself, for the same reason.
openPopup() needs no user gesture here, so Firefox's pref for it has no equal."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_browserAction

HTML = {'Content-Type': 'text/html'}


class TabsQueryPopupTest(FirefoxTest):
    hosts = ('www.example.com',)
    routes = {'/': (200, HTML, b'<!DOCTYPE html><title>example.com</title>')}

    def query(self, query):
        """test_query()."""
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {
                    'gecko': {
                        'id': 'current-window@tests.mozilla.org',
                    },
                },
                'permissions': ['tabs'],
                'browser_action': {
                    'default_popup': 'popup.html',
                },
            },
            use_addon_manager='permanent',
            background=JS('''async function() {
      let query = await new Promise(resolve => {
        browser.test.onMessage.addListener(message => {
          resolve(message);
        });
      });
      let tab = await browser.tabs.create({ url: "http://www.example.com", active: true });
      browser.runtime.onMessage.addListener(message => {
        if (message === "popup-loaded") {
          browser.runtime.sendMessage({ tab, query });
        }
      });
      browser.browserAction.openPopup();
    }'''),
            files={
                'popup.html': '<!DOCTYPE html><meta charset="utf-8">'
                              '<script src="popup.js"></script>',
                'popup.js': JS('''function() {
        browser.runtime.onMessage.addListener(async function({ tab, query }) {
          let tabs = await browser.tabs.query(query);
          browser.test.assertEq(tabs.length, 1, `Got one tab`);
          browser.test.assertEq(tabs[0].id, tab.id, "The tab is the right one");

          browser.test.notifyPass("tabs.query");
        });
        browser.runtime.sendMessage("popup-loaded");
      }'''),
            })

        extension.startup()
        extension.send_message(query)
        extension.await_finish('tabs.query')
        head_browserAction.close_browser_action(self, extension)
        self.browser.close_target(self.browser.page('http://www.example.com/'))
        extension.unload()

    def test_01_query_currentWindow_from_popup(self):
        self.query({'currentWindow': True, 'active': True})

    def test_02_query_lastActiveWindow_from_popup(self):
        self.query({'lastFocusedWindow': True, 'active': True})
