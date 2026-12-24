"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_webRequest_error_after_stopped_or_closed.js.

The add-on's code is Firefox's, as it is. The slow page is of
https://www.example.com, and names an empty icon, so that the tab requests no
favicon. DevTools' Page.stopLoading stands for the click on the stop button."""

import time

from extension_test_utils import JS
from firefox.head import HttpsTest

SLOW_PAGE = 'https://www.example.com/file_slowed_document.sjs'


def slowed_document(_headers):
    def body():
        yield b'<!DOCTYPE html><html><head><link rel="icon" href="data:,"></head><body>'
        time.sleep(5)
        yield b'</body></html>'
    return 200, {'Content-Type': 'text/html', 'Cache-Control': 'no-cache'}, body()


class WebRequestErrorAfterStoppedOrClosedTest(HttpsTest):
    https_host = 'www.example.com'
    https_routes = {'/file_slowed_document.sjs': slowed_document}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # The connection that the browser closes prints no traceback.
        cls.https.httpd.handle_error = lambda *_args: None

    def run_test(self, stop_load):
        extension = self.load_extension(
            manifest={
                'permissions': [
                    'webRequest',
                    'webRequestBlocking',
                    'https://www.example.com/*',
                ],
            },
            background=JS(r'''async function background() {
    let urls = ["https://www.example.com/*"];
    browser.webRequest.onCompleted.addListener(
      details => {
        browser.test.sendMessage("done", {
          msg: "onCompleted",
          requestId: details.requestId,
        });
      },
      { urls }
    );

    browser.webRequest.onBeforeRequest.addListener(
      details => {
        browser.test.sendMessage("onBeforeRequest", {
          requestId: details.requestId,
        });
      },
      { urls },
      ["blocking"]
    );

    browser.webRequest.onErrorOccurred.addListener(
      details => {
        browser.test.sendMessage("done", {
          msg: "onErrorOccurred",
          requestId: details.requestId,
        });
      },
      { urls }
    );
  }'''))
        extension.startup()

        # Open a SLOW_PAGE and don't wait for it to load
        slow_tab = self.browser.new_tab(SLOW_PAGE)

        # Retrieve the requestId from onBeforeRequest
        request = extension.await_message('onBeforeRequest')

        stop_load(slow_tab)

        # Now verify that we got the correct event and request id
        # We shouldn't get the onCompleted message here
        self.is_(extension.await_message('done'),
                 {'msg': 'onErrorOccurred', 'requestId': request['requestId']},
                 'received onErrorOccurred message, and request Ids match')
        extension.unload()

    def test_01_click_stop_button(self):
        """After we cancel a slow page load, we get an error associated with
        our request."""
        tabs = []

        def stop(slow_tab):
            tabs.append(slow_tab)
            slow_tab.call('Page.stopLoading')

        self.run_test(stop)
        self.browser.close_target(tabs[0])

    def test_02_remove_tab(self):
        """After we close the tab corresponding to a slow page load, we get an
        error associated with our request."""
        self.run_test(self.browser.close_target)
