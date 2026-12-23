"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_webrequest_and_proxy_filter.html.

The add-on's code is Firefox's, as it is. http://example.com/ is a local
server here."""

from extension_test_utils import JS, FirefoxTest


class WebRequestAndProxyFilterTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>example.com</title>'),
    }

    # Check that the windowId and tabId filter work as expected in the webRequest
    # and proxy API:
    # - A non-matching windowId / tabId listener won't trigger events.
    # - A matching tabId from a tab triggers the event.
    # - A matching windowId from a tab triggers the event.
    #   (unlike test_ext_webrequest_filter.html, this also works on Android)
    # - Requests from background pages can be matched with windowId and tabId -1.
    def test_01_filter_tabId_and_windowId(self):
        tab_script = JS(r'''async function tabScript() {
    let pendingExpectations = new Set();
    // Helper to detect completion of expected requests.
    function watchExpected(filter, desc) {
      desc += ` - ${JSON.stringify(filter)}`;
      const DESC_PROXY = `${desc} (proxy)`;
      const DESC_WEBREQUEST = `${desc} (webRequest)`;
      pendingExpectations.add(DESC_PROXY);
      pendingExpectations.add(DESC_WEBREQUEST);
      browser.proxy.onRequest.addListener(() => {
        pendingExpectations.delete(DESC_PROXY);
      }, filter);
      browser.webRequest.onBeforeRequest.addListener(
        () => {
          pendingExpectations.delete(DESC_WEBREQUEST);
        },
        filter,
        ["blocking"]
      );
    }

    // Helper to detect unexpected requests.
    function watchUnexpected(filter, desc) {
      desc += ` - ${JSON.stringify(filter)}`;
      browser.proxy.onRequest.addListener(() => {
        browser.test.fail(`${desc} - unexpected proxy event`);
      }, filter);
      browser.webRequest.onBeforeRequest.addListener(() => {
        browser.test.fail(`${desc} - unexpected webRequest event`);
      }, filter);
    }

    function registerExpectations(url, windowId, tabId) {
      const urls = [url];
      watchUnexpected({ urls, windowId: 0 }, "non-matching windowId");
      watchUnexpected({ urls, tabId: 0 }, "non-matching tabId");

      watchExpected({ urls, windowId }, "windowId matches");
      watchExpected({ urls, tabId }, "tabId matches");
    }

    try {
      let { windowId, tabId } = await browser.runtime.sendMessage("getIds");
      browser.test.log(`Dummy tab has: tabId=${tabId} windowId=${windowId}`);
      registerExpectations("http://example.com/?tab", windowId, tabId);
      registerExpectations("http://example.com/?bg", -1, -1);

      // Call an API method implemented in the parent process to ensure that
      // the listeners have been registered (workaround for bug 1300234).
      // There is a .catch() at the end because the call is rejected on Android.
      await browser.proxy.settings.get({}).catch(() => {});

      browser.test.log("Triggering request from background page.");
      await browser.runtime.sendMessage("triggerBackgroundRequest");

      browser.test.log("Triggering request from tab.");
      await fetch("http://example.com/?tab");

      browser.test.assertEq(0, pendingExpectations.size, "got all events");
      for (let description of pendingExpectations) {
        browser.test.fail(`Event not observed: ${description}`);
      }
    } catch (e) {
      browser.test.fail(`Unexpected test failure: ${e} :: ${e.stack}`);
    }
    browser.runtime.sendMessage("testCompleted");
  }''')

        extension = self.load_extension(
            manifest={
                'permissions': [
                    'proxy',
                    'webRequest',
                    'webRequestBlocking',
                    'http://example.com/*',
                ],
            },
            background=JS(r'''function background() {
    browser.runtime.onMessage.addListener(async (msg, sender) => {
      if (msg === "getIds") {
        return { windowId: sender.tab.windowId, tabId: sender.tab.id };
      }
      if (msg === "triggerBackgroundRequest") {
        await fetch("http://example.com/?bg");
      }
      if (msg === "testCompleted") {
        await browser.tabs.remove(sender.tab.id);
        browser.test.sendMessage("testCompleted");
      }
    });
    browser.tabs.create({
      url: browser.runtime.getURL("tab.html"),
    });
  }'''),
            files={
                'tab.html': '<!DOCTYPE html><script src="tab.js"></script>',
                'tab.js': tab_script,
            })
        extension.startup()

        extension.await_message('testCompleted')
        extension.unload()
