"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sessions_restore.js.

The add-ons' code is Firefox's, as it is. Web pages take the place of Firefox's
about: pages. checkLocalTab() reads the restored tab with the tabs API of
another add-on.

Left out: how many times onChanged has fired. Chromium also fires it for other
changes of its list of closed tabs. The test checks that it fires after each
step.
"""

import json

from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest
from firefox import head_sessions
from harness import wait_for

URLS = [f'http://example.com/?{name}' for name in ('config', 'robots', 'mozilla')]


class SessionsRestoreTest(FirefoxTest):

    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)
    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'},
                    b'<!DOCTYPE html><title>example.com</title>')}

    def test_01_sessions_restore(self):
        windows = head_sessions.Windows(self)
        extension = self.load_extension(
            manifest={
                'permissions': ['sessions', 'tabs'],
            },
            background=JS('''function background() {
    let notificationCount = 0;
    browser.sessions.onChanged.addListener(() => {
      notificationCount++;
      browser.test.sendMessage("notificationCount", notificationCount);
    });
    browser.test.onMessage.addListener((msg, data) => {
      if (msg == "check-sessions") {
        browser.sessions.getRecentlyClosed().then(recentlyClosed => {
          browser.test.sendMessage("recentlyClosed", recentlyClosed);
        });
      } else if (msg == "restore") {
        browser.sessions.restore(data).then(sessions => {
          browser.test.sendMessage("restored", sessions);
        });
      } else if (msg == "restore-reject") {
        browser.sessions.restore("not-a-valid-session-id").then(
          () => {
            browser.test.fail("restore rejected with an invalid sessionId");
          },
          error => {
            browser.test.assertTrue(
              error.message.includes(
                "Invalid sessionId: not-a-valid-session-id."
              )
            );
            browser.test.sendMessage("restore-rejected");
          }
        );
      }
    });
    browser.test.sendMessage("ready");
  }'''))

        count = 0

        def notified(value):
            nonlocal count
            count = value
        extension.on_message('notificationCount', notified)

        def assert_notified(step):
            """assertNotificationCount(): onChanged has fired since the last
            call, after `step`."""
            nonlocal seen
            self.wait_reports(lambda: count > seen, 'sessions.onChanged')
            seen = count
        seen = 0

        extension.startup()

        def check_local_tab(tab, expected_url):
            def url():
                found = windows.eval(f'return browser.tabs.get({tab["id"]});')
                return found.get('url') or found.get('pendingUrl')
            wait_for(lambda: url() == expected_url,
                     what=f'the restored tab to have the url {expected_url}')

        def restore(*args):
            extension.send_message('restore', *args)
            assert_notified('restore')
            return extension.await_message('restored')

        def recently_closed():
            extension.send_message('check-sessions')
            return extension.await_message('recentlyClosed')

        def check_restored_window(restored):
            tabs = restored['window']['tabs']
            self.is_(len(tabs), 3, 'restore returned a window with the expected number of tabs')
            for tab, url in zip(tabs, URLS):
                check_local_tab(tab, url)

        extension.await_message('ready')

        windows.open_and_close(URLS)
        assert_notified('close the window')

        # Check that our expected window is the most recently closed.
        self.is_(len(recently_closed()[0]['window']['tabs']), 3,
                 'most recently closed window has the expected number of tabs')

        # Restore the window.
        restored = restore()
        check_restored_window(restored)

        # Close the window again.
        windows.close(restored['window']['id'])
        assert_notified('close the window')

        # Restore the window using the sessionId.
        restored = restore(recently_closed()[0]['window']['sessionId'])
        check_restored_window(restored)

        # Close the window again.
        windows.close(restored['window']['id'])
        assert_notified('close the window')

        # Open and close a tab.
        url = URLS[1]
        self.browser.close_target(self.open_tab(url))
        assert_notified('close the tab')

        # Restore the most recently closed item.
        tab = restore().get('tab')
        self.check(tab, 'restore returned a tab')
        check_local_tab(tab, url)

        # Close the tab again.
        windows.eval(f'await browser.tabs.remove({json.dumps(tab["id"])});')
        assert_notified('close the tab')

        # Restore the tab using the sessionId.
        tab = restore(recently_closed()[0]['tab']['sessionId']).get('tab')
        self.check(tab, 'restore returned a tab')
        check_local_tab(tab, url)

        # Close the tab again.
        windows.eval(f'await browser.tabs.remove({json.dumps(tab["id"])});')
        assert_notified('close the tab')

        # Try to restore something with an invalid sessionId.
        extension.send_message('restore-reject')
        extension.await_message('restore-rejected')

        extension.unload()
        windows.extension.unload()

    def test_02_sessions_event_page(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'eventpage@sessions'}},
                'permissions': ['sessions', 'tabs'],
                'background': {'persistent': False},
            },
            background=JS('''function background() {
      browser.sessions.onChanged.addListener(() => {
        browser.test.sendMessage("changed");
      });
      browser.test.sendMessage("ready");
    }'''))

        extension.startup()
        extension.await_message('ready')
        windows = head_sessions.Windows(self)

        # test events waken background
        extension.terminate_background()
        windows.open_and_close(URLS)

        extension.await_message('ready')
        extension.await_message('changed')

        # onChanged may fire more than once.
        extension.unload(check=False)
        windows.extension.unload()
