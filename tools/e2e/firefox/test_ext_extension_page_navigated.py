"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_extension_page_navigated.js.

The add-ons' code is Firefox's. ExtensionTestUtils.fetch() is a tab that goes
to the page and fetches from it. Left out: the add-on's contexts in Gecko, and
whether they are active, which only Gecko's own objects tell; the port checks
that a page that was left gets no event."""

import json

from extension_test_utils import JS, FirefoxTest

HTML = {'Content-Type': 'text/html'}

EXTENSION_PAGE = r'''async function (pageName) {
    browser.webRequest.onBeforeRequest.addListener(
      details => {
        browser.test.log(
          `${pageName} got a webRequest.onBeforeRequest event: ${details.url}`
        );
        browser.test.sendMessage(`event-received:${pageName}`);
      },
      { urls: ["http://example.com/request*"] }
    );

    // Calling an API implemented in the parent process to make sure
    // the webRequest.onBeforeRequest listener is got registered in
    // the parent process by the time the test is going to expect that
    // listener to intercept a test web request.
    await browser.runtime.getBrowserInfo();
    browser.test.sendMessage(`page-loaded:${pageName}`);
  }'''

EVENTS_PAGE = JS(r'''function () {
        window.addEventListener(
          "pageshow",
          () => {
            browser.test.log("Extension page got a pageshow event");
            browser.test.sendMessage("extpage:pageshow");
          },
          { once: true }
        );
        window.addEventListener(
          "pagehide",
          () => {
            browser.test.log("Extension page got a pagehide event");
            browser.test.sendMessage("extpage:pagehide");
          },
          { once: true }
        );
      }''')


def create_test_ext_page(script):
    return f'''<!DOCTYPE html>
    <html>
      <head>
       <meta charset="utf-8">
       <script src="{script}"></script>
      </head>
    </html>
  '''


class ExtensionPageNavigatedTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/': (200, HTML, b'<!DOCTYPE html><title>test webpage</title>'),
        '/request1': (200, HTML, b''),
        '/request2': (200, HTML, b''),
    }

    def fetch(self, url):
        page = self.open_tab('http://example.com/')
        page.eval(f'fetch({json.dumps(url)}).then(() => 0)')
        self.browser.close_target(page)

    def test_01_extension_page_sameprocess_navigation(self):
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', 'http://example.com/*']},
            files={
                'extpage1.html': create_test_ext_page('extpage1.js'),
                'extpage1.js': JS(EXTENSION_PAGE, json.dumps('extpage1')),
                'extpage2.html': create_test_ext_page('extpage2.js'),
                'extpage2.js': JS(EXTENSION_PAGE, json.dumps('extpage2')),
            })

        extension.startup()

        base = f'chrome-extension://{extension.id}/'
        ext_page = self.open_tab(base + 'extpage1.html')
        extension.await_message('page-loaded:extpage1')

        self.fetch('http://example.com/request1')
        extension.await_message('event-received:extpage1')

        # Load a second extension page in the same browser element
        self.load_url(ext_page, base + 'extpage2.html')
        extension.await_message('page-loaded:extpage2')

        # We only expect extpage2 to be able to receive API events. Another
        # one would be left in the queue, which unload() checks.
        self.fetch('http://example.com/request2')
        extension.await_message('event-received:extpage2')

        self.browser.close_target(ext_page)
        extension.unload()

    def test_02_extension_page_context_navigated_to_web_page(self):
        extension = self.load_extension(
            files={
                'extpage.html': create_test_ext_page('extpage.js'),
                'extpage.js': EVENTS_PAGE,
            })

        extension.startup()

        ext_page_url = f'chrome-extension://{extension.id}/extpage.html'

        # Opening extension page in a browser element
        ext_page = self.open_tab(ext_page_url)
        extension.await_message('extpage:pageshow')

        # Load a webpage in the same browser element
        self.load_url(ext_page, 'http://example.com/')
        extension.await_message('extpage:pagehide')

        # Open extension page in a second browser element
        ext_page2 = self.open_tab(ext_page_url)
        extension.await_message('extpage:pageshow')

        self.browser.close_target(ext_page)
        self.load_url(ext_page2, 'http://example.com/')
        extension.await_message('extpage:pagehide')
        self.browser.close_target(ext_page2)
        extension.unload()
