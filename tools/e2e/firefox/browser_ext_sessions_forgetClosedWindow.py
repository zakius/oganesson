"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sessions_forgetClosedWindow.js.

The add-ons' code is Firefox's, as it is. The windows that close hold two web
pages, not a blank tab and an about: page: Chromium lists a closed window with
only one page worth keeping as a closed tab. The add-on opens them and closes
them as one, since DevTools closes tab by tab."""

import json

from extension_test_utils import JS, FirefoxTest

BACKGROUND = '''function background() {
    browser.test.onMessage.addListener((msg, sessionId) => {
      if (msg === "check-sessions") {
        browser.sessions.getRecentlyClosed().then(recentlyClosed => {
          browser.test.sendMessage("recentlyClosed", recentlyClosed);
        });
      } else if (msg === "forget-window") {
        browser.sessions.forgetClosedWindow(sessionId).then(
          () => {
            browser.test.sendMessage("forgot-window");
          },
          error => {
            browser.test.sendMessage("forget-reject", error.message);
          }
        );
      }
    });
  }'''


class SessionsForgetClosedWindowTest(FirefoxTest):

    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'},
                    b'<!DOCTYPE html><title>example.com</title>')}

    def get_extension(self, incognito_override=None):
        return self.load_extension(manifest={'permissions': ['sessions', 'tabs']},
                                   background=JS(BACKGROUND),
                                   incognito_override=incognito_override)

    def open_and_close_window(self, extension, incognito=False):
        worker = self.browser.extension_background(extension.id)
        try:
            worker.eval("""(async () => {
                const until = async check => {
                    while (!await check()) {
                        await new Promise(resolve => setTimeout(resolve, 100));
                    }
                };
                const {id} = await browser.windows.create({
                    url: ['http://example.com/?1', 'http://example.com/?2'],
                    incognito: %s,
                });
                await until(async () => {
                    const tabs = await browser.tabs.query({windowId: id});
                    return tabs.length == 2 && tabs.every(
                        t => t.status == 'complete' && t.url.startsWith('http://example.com/'));
                });
                await browser.windows.remove(id);
                await until(async () => (await browser.windows.getAll()).every(w => w.id != id));
            })()""" % json.dumps(incognito))
        finally:
            worker.close()

    def recently_closed(self, extension):
        extension.send_message('check-sessions')
        return extension.await_message('recentlyClosed')

    def test_01_sessions_forget_closed_window(self):
        extension = self.get_extension()
        extension.startup()

        self.open_and_close_window(extension)
        self.open_and_close_window(extension)

        recently_closed = self.recently_closed(extension)
        session_id = recently_closed[0]['window']['sessionId']

        # Check that forgetting a window works properly
        extension.send_message('forget-window', session_id)
        extension.await_message('forgot-window')
        remaining = self.recently_closed(extension)
        self.is_(len(remaining), len(recently_closed) - 1, 'One window was forgotten.')
        self.is_(remaining[0]['window']['sessionId'], recently_closed[1]['window']['sessionId'],
                 'The correct window was forgotten.')

        # Check that re-forgetting the same window fails properly
        extension.send_message('forget-window', session_id)
        self.is_(extension.await_message('forget-reject'),
                 f'Could not find closed window using sessionId {session_id}.',
                 'The error of a forgotten window')

        remaining = self.recently_closed(extension)
        self.is_(len(remaining), len(recently_closed) - 1, 'No extra window was forgotten.')
        self.is_(remaining[0]['window']['sessionId'], recently_closed[1]['window']['sessionId'],
                 'The correct window remains.')

        extension.unload()

    def test_02_sessions_forget_closed_window_private(self):
        pb_extension = self.get_extension('spanning')
        pb_extension.startup()
        extension = self.get_extension('not_allowed')
        extension.startup()

        # In Firefox's test, the window that the first test leaves is here too.
        self.open_and_close_window(pb_extension, incognito=True)
        self.open_and_close_window(pb_extension, incognito=True)

        recently_closed = self.recently_closed(pb_extension)
        window = recently_closed[0]['window']

        extension.send_message('forget-window', window['sessionId'])
        extension.await_message('forgot-window')
        remaining = self.recently_closed(extension)
        self.is_(len(remaining), len(recently_closed) - 1, 'One window was forgotten.')
        self.check(not window.get('incognito'), 'not an incognito window')

        extension.unload()
        pb_extension.unload()
