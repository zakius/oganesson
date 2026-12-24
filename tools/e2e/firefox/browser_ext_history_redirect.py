"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_history_redirect.js.

The add-on's code is Firefox's, as it is. mochi.test:8888 is a local server.
The visit reaches the history a moment after the page has loaded, so the test
asks for it until it is there.

Left out: history.search() for the address that redirected. Chromium's search
has only the page at the end of the redirects.
"""

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

BASE = 'http://mochi.test:8888/browser/browser/components/extensions/test/browser'
REDIRECT_URL = BASE + '/redirection.sjs'
REDIRECTED_URL = BASE + '/dummy_page.html'
PATH = BASE.removeprefix('http://mochi.test:8888')


class HistoryRedirectTest(FirefoxTest):

    hosts = ('mochi.test',)
    routes = {
        f'{PATH}/redirection.sjs': (302, {'Location': 'dummy_page.html'}, b''),
        f'{PATH}/dummy_page.html': (200, {'Content-Type': 'text/html'},
                                    b'<!DOCTYPE html><title>Dummy test page</title>'),
    }

    def test_01_history_redirect(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['history'],
            },
            background=JS('''function background() {
    browser.test.onMessage.addListener(async (msg, url) => {
      switch (msg) {
        case "delete-all": {
          let results = await browser.history.deleteAll();
          browser.test.sendMessage("delete-all-result", results);
          break;
        }
        case "search": {
          let results = await browser.history.search({
            text: url,
            startTime: new Date(0),
          });
          browser.test.sendMessage("search-result", results);
          break;
        }
        case "get-visits": {
          let results = await browser.history.getVisits({ url });
          browser.test.sendMessage("get-visits-result", results);
          break;
        }
      }
    });

    browser.test.sendMessage("ready");
  }'''))

        extension.startup()
        extension.await_message('ready')

        extension.send_message('delete-all')
        extension.await_message('delete-all-result')

        tab = self.browser.new_tab(REDIRECT_URL)
        tab.wait_loaded(REDIRECTED_URL)
        self.is_(tab.eval('location.href'), REDIRECTED_URL, 'redirected to the expected location')

        def get_visits():
            extension.send_message('get-visits', REDIRECT_URL)
            return extension.await_message('get-visits-result')
        visits = wait_for(get_visits, what='the visit')
        self.is_(len(visits), 1, 'getVisits returned expected length of visits')

        self.browser.close_target(tab)
        extension.unload()
