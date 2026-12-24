"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sessions_incognito.js.

The add-on's code is Firefox's, as it is. getIncognitoWindow() is head.py's.
The test's browser has closed no tab or window before.

Left out: restore() with the session ID of the closed private tab. Chromium
keeps no closed tabs of private windows, so there is no such ID.
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head


class SessionsIncognitoTest(FirefoxTest):

    hosts = ('mochi.test', 'example.com')
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>page</title>')}

    def test_01_sessions_tab_value_private(self):
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {
                    'gecko': {
                        'id': 'exampleextension@mozilla.org',
                    },
                },
                'permissions': ['sessions'],
            },
            background=JS('''function background() {
      browser.test.onMessage.addListener(async (msg, pbw) => {
        if (msg == "value") {
          await browser.test.assertRejects(
            browser.sessions.setWindowValue(pbw.windowId, "foo", "bar"),
            /Invalid window ID/,
            "should not be able to set incognito window session data"
          );
          await browser.test.assertRejects(
            browser.sessions.getWindowValue(pbw.windowId, "foo"),
            /Invalid window ID/,
            "should not be able to get incognito window session data"
          );
          await browser.test.assertRejects(
            browser.sessions.removeWindowValue(pbw.windowId, "foo"),
            /Invalid window ID/,
            "should not be able to remove incognito window session data"
          );
          await browser.test.assertRejects(
            browser.sessions.setTabValue(pbw.tabId, "foo", "bar"),
            /Invalid tab ID/,
            "should not be able to set incognito tab session data"
          );
          await browser.test.assertRejects(
            browser.sessions.getTabValue(pbw.tabId, "foo"),
            /Invalid tab ID/,
            "should not be able to get incognito tab session data"
          );
          await browser.test.assertRejects(
            browser.sessions.removeTabValue(pbw.tabId, "foo"),
            /Invalid tab ID/,
            "should not be able to remove incognito tab session data"
          );
        }
        if (msg == "restore") {
          await browser.test.assertRejects(
            browser.sessions.restore(),
            /Could not restore object/,
            "should not be able to restore incognito last window session data"
          );
          if (pbw) {
            await browser.test.assertRejects(
              browser.sessions.restore(pbw.sessionId),
              /Could not restore object/,
              `should not be able to restore incognito session ID ${pbw.sessionId} session data`
            );
          }
        }
        browser.test.sendMessage("done");
      });
    }'''))

        page, details = head.get_incognito_window(self, 'http://mochi.test:8888/')
        window_id = head.window_of(self, page)
        extension.startup()

        # Test value set/get APIs on a private window and tab.
        extension.send_message('value', details)
        extension.await_message('done')

        # Test restoring a private tab: a second one, so that the window stays.
        self.browser.key('ctrl+t')
        self.browser.close_target(page)
        extension.send_message('restore')
        extension.await_message('done')

        # Test restoring a private window.
        head.close_window(self, window_id)

        # If the window gets restored, test will fail with an unclosed window.
        windows = head.window_ids(self)
        extension.send_message('restore')
        extension.await_message('done')
        self.is_(head.window_ids(self), windows, 'No window was restored')

        extension.unload()
