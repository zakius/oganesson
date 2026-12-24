"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_runtime_getBackgroundPage.js.

The add-ons' code is Firefox's, as it is. Left out:
test_getBackgroundPage_serviceWorker, which Firefox skips, as it has no
service worker backgrounds."""

from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest

NO_BACKGROUND_PAGE = JS(r'''async function testBackground() {
  let page = await browser.runtime.getBackgroundPage();
  browser.test.assertEq(
    page,
    null,
    "getBackgroundPage returned null as expected"
  );
  browser.test.sendMessage("page-ready");
}''')

EVENT_PAGE_BACKGROUND = JS(r'''async function background() {
  // eslint-disable-next-line no-unused-vars
  window.hello = () => {
    browser.test.sendMessage("hello");
  };

  browser.test.sendMessage("ready");
}''')

EVENT_PAGE_PAGE = JS(r'''async function wakeupBackground() {
  let page = await browser.runtime.getBackgroundPage();
  page.hello();
  browser.test.sendMessage("page-ready");
}''')

PAGE_HTML = '''
      <!DOCTYPE html>
      <html>
      <head><meta charset="utf-8"></head>
      <body>
      <script src="page.js"></script>
      </body></html>
      '''


class RuntimeGetBackgroundPageTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)

    def test_01_getBackgroundPage_noBackground(self):
        extension = self.load_extension(
            files={
                'page.html': PAGE_HTML,
                'page.js': NO_BACKGROUND_PAGE,
            })
        extension.startup()
        content_page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        extension.await_message('page-ready')
        self.browser.close_target(content_page)

        extension.unload()

    def test_02_getBackgroundPage_eventpage(self):
        extension = self.load_extension(
            manifest={
                'background': {'persistent': False},
            },
            files={
                'page.html': PAGE_HTML,
                'page.js': EVENT_PAGE_PAGE,
            },
            background=EVENT_PAGE_BACKGROUND)

        extension.startup()
        extension.await_message('ready')

        extension.terminate_background()

        # wake up the background
        content_page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        extension.await_message('ready')
        extension.await_message('hello')
        extension.await_message('page-ready')
        self.browser.close_target(content_page)

        extension.unload()
