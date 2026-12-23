"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_background_global_history.js.

The add-on's code is Firefox's, as it is. PlacesTestUtils.isPageInDB(), a
look into Firefox's history database, is a second add-on's history.search()
here, which finds every page in the browser's history. It finds a page of
mochi.test that the test opens first, so an empty answer can't pass.
"""

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

VISITED = 'http://mochi.test:8888/'


class BackgroundGlobalHistoryTest(FirefoxTest):
    hosts = ('mochi.test',)
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>visited</title>')}

    def test_01_global_history(self):
        extension = self.load_extension(background=JS('''function background() {
      browser.test.sendMessage("background-loaded", location.href);
    }'''))

        extension.startup()

        background_url = extension.await_message('background-loaded')

        extension.unload()

        page = self.open_tab(VISITED)
        self.addCleanup(self.browser.close_target, page)
        reader = self.load_extension(manifest={'permissions': ['history']}, background='')
        reader.startup()
        background = self.browser.extension_background(reader.id)

        def is_page_in_history(url):
            found = background.eval(
                'chrome.history.search({text: "", startTime: 0, maxResults: 1000})'
                '.then(pages => pages.map(page => page.url))', gesture=False)
            return url in found

        wait_for(lambda: is_page_in_history(VISITED), what=f'{VISITED} in the history')
        self.is_(is_page_in_history(background_url), False,
                 'Background URL should not be in history database')
        background.close()
        reader.unload()
