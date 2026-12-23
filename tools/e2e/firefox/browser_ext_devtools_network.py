"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_devtools_network.js.

The add-on's code is Firefox's but for `window.wrappedJSObject.location`, the
page's own location, which is `window.location` here: content scripts have no
wrappedJSObject yet (zakius/dubna#100), and this file tests devtools.network."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_devtools
from harness import wait_for

BACKGROUND = '''function background() {
  browser.test.onMessage.addListener(msg => {
    let code;
    if (msg === "navigate") {
      code = "window.wrappedJSObject.location.href = 'http://example.com/';";
      browser.tabs.executeScript({ code });
    } else if (msg === "reload") {
      code = "window.wrappedJSObject.location.reload(true);";
      browser.tabs.executeScript({ code });
    }
  });
  browser.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
    if (changeInfo.status === "complete" && tab.url === "http://example.com/") {
      browser.test.sendMessage("tabUpdated");
    }
  });
  browser.test.sendMessage("ready");
}'''.replace('wrappedJSObject.', '')

DEVTOOLS_PAGE = '''function devtools_page() {
  let eventCount = 0;
  let listener = url => {
    eventCount++;
    browser.test.assertEq(
      "http://example.com/",
      url,
      "onNavigated received the expected url."
    );
    browser.test.sendMessage("onNavigatedFired", eventCount);

    if (eventCount === 2) {
      eventCount = 0;
      browser.devtools.network.onNavigated.removeListener(listener);
    }
  };
  browser.devtools.network.onNavigated.addListener(listener);

  let harLogCount = 0;
  let harListener = async msg => {
    if (msg !== "getHAR") {
      return;
    }

    harLogCount++;

    const harLog = await browser.devtools.network.getHAR();
    browser.test.sendMessage("getHAR-result", harLog);

    if (harLogCount === 3) {
      harLogCount = 0;
      browser.test.onMessage.removeListener(harListener);
    }
  };
  browser.test.onMessage.addListener(harListener);

  let requestFinishedListener = async request => {
    browser.test.assertTrue(request.request, "Request entry must exist");
    browser.test.assertTrue(request.response, "Response entry must exist");

    browser.test.sendMessage("onRequestFinished");

    // Get response content using callback
    request.getContent((content, encoding) => {
      browser.test.sendMessage("onRequestFinished-callbackExecuted", [
        content,
        encoding,
      ]);
    });

    // Get response content using returned promise
    request.getContent().then(([content, encoding]) => {
      browser.test.sendMessage("onRequestFinished-promiseResolved", [
        content,
        encoding,
      ]);
    });

    browser.devtools.network.onRequestFinished.removeListener(
      requestFinishedListener
    );
  };

  browser.test.onMessage.addListener(msg => {
    if (msg === "addOnRequestFinishedListener") {
      browser.devtools.network.onRequestFinished.addListener(
        requestFinishedListener
      );
    }
  });
  browser.test.sendMessage("devtools-page-loaded");
}'''

EXT_DATA = {
    'background': JS(BACKGROUND),
    'manifest': {
        'permissions': ['tabs', 'http://mochi.test/', 'http://example.com/'],
        'devtools_page': 'devtools_page.html',
    },
    'files': {
        'devtools_page.html': head_devtools.create_page('devtools_page.js'),
        'devtools_page.js': JS(DEVTOOLS_PAGE),
    },
}


class DevToolsNetworkTest(FirefoxTest):
    hosts = ('mochi.test', 'example.com')
    routes = head_devtools.ROUTES

    def start(self):
        """The tab, the add-on and the toolbox that each task starts with."""
        tab = self.open_tab('http://mochi.test:8888/')
        extension = self.load_extension(**EXT_DATA)
        extension.startup()
        extension.await_message('ready')

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools-page-loaded')
        return tab, extension, toolbox

    def shutdown(self, tab, extension, toolbox):
        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)

    def navigate_toolbox_target(self, extension, toolbox):
        """navigateToolboxTarget()."""
        extension.send_message('navigate')
        extension.await_message('tabUpdated')
        extension.await_message('onNavigatedFired')
        wait_for(lambda: 'http://example.com/' in toolbox.request_urls(),
                 what='the request in the network monitor')

    def test_01_devtools_network_on_navigated(self):
        tab, extension, toolbox = self.start()

        extension.send_message('navigate')
        extension.await_message('tabUpdated')
        self.is_(extension.await_message('onNavigatedFired'), 1,
                 'The expected number of events were fired.')

        extension.send_message('reload')
        extension.await_message('tabUpdated')
        self.is_(extension.await_message('onNavigatedFired'), 2,
                 'The expected number of events were fired.')

        # do a reload after the listener has been removed, do not expect a message to be sent
        extension.send_message('reload')
        extension.await_message('tabUpdated')

        self.shutdown(tab, extension, toolbox)

    def test_02_devtools_network_get_har(self):
        tab, extension, toolbox = self.start()

        def entries():
            extension.send_message('getHAR')
            return extension.await_message('getHAR-result')['entries']

        # Get HAR, it should be empty since no data collected yet.
        self.is_(len(entries()), 0, 'HAR log should be empty')

        # Reload the page to collect some HTTP requests.
        self.navigate_toolbox_target(extension, toolbox)

        # Get HAR, it should not be empty now.
        self.is_(len(entries()), 1, 'HAR log should not be empty')

        # Select the Net panel and reload page again.
        toolbox.select('network')
        self.navigate_toolbox_target(extension, toolbox)

        # Get HAR again, it should not be empty even if
        # the Network panel is selected now.
        self.is_(len(entries()), 1, 'HAR log should not be empty')

        self.shutdown(tab, extension, toolbox)

    def test_03_devtools_network_on_request_finished(self):
        tab, extension, toolbox = self.start()

        # Wait the extension to subscribe the onRequestFinished listener.
        extension.send_message('addOnRequestFinishedListener')
        toolbox.wait_request_listener()

        # Reload the page
        self.navigate_toolbox_target(extension, toolbox)
        extension.await_message('onRequestFinished')

        # Wait for response content being fetched.
        callback_res = extension.await_message('onRequestFinished-callbackExecuted')
        promise_res = extension.await_message('onRequestFinished-promiseResolved')

        self.check(callback_res[0].startswith('<!DOCTYPE html>'),
                   'The expected content has been retrieved.')
        self.is_(callback_res[1], 'text/html; charset=utf-8',
                 'The expected content has been retrieved.')
        self.is_(promise_res, callback_res,
                 'The resolved value is equal to the one received in the callback API mode')

        self.shutdown(tab, extension, toolbox)
