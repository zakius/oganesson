"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_contentscript_sender_url.js.

The add-on's code is Firefox's, as it is. The browser's own page is
chrome://version/ in place of about:robots."""

from extension_test_utils import JS, FirefoxTest
from firefox.head import png, tab_location
from harness import wait_for

IMAGE = '/browser/browser/components/extensions/test/browser/ctxmenu-image.png'
BROWSER_PAGE = 'chrome://version/'


class ContentScriptSenderUrlTest(FirefoxTest):
    hosts = ('mochi.test',)
    routes = {IMAGE: (200, {'Content-Type': 'image/png'}, png())}
    # The page has to load again on the way back.
    browser_args = (*FirefoxTest.browser_args, '--disable-back-forward-cache')

    def test_sender_url(self):
        extension = self.load_extension(
            manifest={'content_scripts': [{
                'matches': ['http://mochi.test/*', 'file:///*'],
                'run_at': 'document_start',
                'js': ['script.js'],
            }]},
            background=JS('''() => {
      browser.runtime.onMessage.addListener((msg, sender) => {
        browser.test.log("Message received.");
        browser.test.sendMessage("sender.url", sender.url);
        browser.test.sendMessage("sender.origin", sender.origin);
      });
    }'''),
            files={'script.js': JS('''() => {
        browser.test.log("Content script loaded.");
        browser.runtime.sendMessage(0);
      }''')})
        extension.startup()

        def check_image():
            self.assertEqual(extension.await_message('sender.url'), image, 'Correct sender.url')
            self.assertEqual(extension.await_message('sender.origin'), 'http://mochi.test:8888',
                             'Correct sender.origin')
            # The script runs before DevTools has the tab's new page.
            wait_for(lambda: tab_location(page) == image, what='the image')

        image = f'http://mochi.test:8888{IMAGE}'
        page = self.open_tab(BROWSER_PAGE)
        page.call('Page.navigate', url=image)
        check_image()
        page.back()
        wait_for(lambda: tab_location(page) == BROWSER_PAGE, what="the browser's page")
        # Another process has the browser's page, and DevTools needs a session of it.
        page = self.browser.page(BROWSER_PAGE)
        page.back(-1)  # Forward.
        check_image()
        self.browser.close_target(page)

        dummy = self.browser.root / 'file_dummy.html'
        dummy.write_text('<html><body><p>Dummy test page</p></body></html>')
        page = self.open_tab(dummy.as_uri())
        self.assertEqual(extension.await_message('sender.url'), dummy.as_uri(), 'Correct sender.url')
        self.assertEqual(extension.await_message('sender.origin'), 'null', 'Correct sender.origin')
        self.browser.close_target(page)
        extension.unload()
