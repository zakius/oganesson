"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_chrome_ext_webrequest_mozextension.html.

The add-ons' code is Firefox's, but for the pattern moz-extension://*/*, which
is chrome-extension://*/* here. Left out: test_webRequest_no_mozextension_permission,
Firefox's console warnings for moz-extension: patterns in `permissions`."""

from extension_test_utils import JS, FirefoxTest

PAGE = '''        <!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
          </head>
          <body>
            <h1>moz-extension file</h1>
          </body>
        </html>'''


class WebRequestMozExtensionTest(FirefoxTest):

    def setUp(self):
        super().setUp()
        self.peak_achu = self.load_extension(
            manifest={
                'permissions': [
                    'webRequest',
                    '<all_urls>',
                ],
            },
            background=JS(r'''function background() {
      // ID for the extension in the tests.  Try to observe it to ensure we cannot.
      browser.webRequest.onBeforeRequest.addListener(details => {
        browser.test.notifyFail(`PeakAchu onBeforeRequest ${details.url}`);
      }, {urls: ["<all_urls>", "chrome-extension://*/*"]});

      browser.test.onMessage.addListener((msg, extensionUrl) => {
        browser.test.log(`spying for ${extensionUrl}`);
        browser.webRequest.onBeforeRequest.addListener(details => {
          browser.test.notifyFail(`PeakAchu onBeforeRequest ${details.url}`);
        }, {urls: [extensionUrl]});
      });
    }'''))
        self.peak_achu.startup()

    def test_01_webRequest_mozextension_fetch(self):
        # Use webrequest to monitor the add-on's own requests
        extension = self.load_extension(
            manifest={
                'permissions': [
                    'webRequest',
                    'webRequestBlocking',
                    'tabs',
                    '<all_urls>',
                ],
            },
            files={'fetched.html': PAGE},
            background=JS(r'''function background() {
    let page = browser.runtime.getURL("fetched.html");
    browser.webRequest.onBeforeRequest.addListener(details => {
      browser.test.assertEq(details.url, page, "got correct url in onBeforeRequest");
      browser.test.sendMessage("request-started");
    }, {urls: [browser.runtime.getURL("*")]}, ["blocking"]);
    browser.webRequest.onCompleted.addListener(details => {
      browser.test.assertEq(details.url, page, "got correct url in onCompleted");
      browser.test.sendMessage("request-complete");
    }, {urls: [browser.runtime.getURL("*")]});

    browser.test.onMessage.addListener(() => {
      fetch(page).then(() => {
        browser.test.notifyPass("fetch success");
        browser.test.sendMessage("done");
      }, () => {
        browser.test.fail("fetch failed");
        browser.test.sendMessage("done");
      });
    });
    browser.test.sendMessage("extensionUrl", browser.runtime.getURL("*"));
  }'''))
        extension.startup()
        # send the url for this extension to the monitoring extension
        self.peak_achu.send_message('extensionUrl', extension.await_message('extensionUrl'))

        extension.send_message('testFetch')
        extension.await_message('request-started')
        extension.await_message('request-complete')
        extension.await_finish('fetch success')
        extension.await_message('done')
        extension.unload()
        self.peak_achu.unload()

    def test_02_webRequest_mozextension_tab_query(self):
        extension = self.load_extension(
            manifest={
                'permissions': [
                    'webRequest',
                    'tabs',
                    '<all_urls>',
                ],
            },
            files={'tab.html': PAGE},
            background=JS(r'''function background() {
    browser.test.sendMessage("extensionUrl", browser.runtime.getURL("*"));
    let page = browser.runtime.getURL("tab.html");

    async function onUpdated(tabId, tabInfo, tab) {
      if (tabInfo.status !== "complete") {
        return;
      }
      browser.test.log(`tab created ${tabId} ${JSON.stringify(tabInfo)} ${tab.url}`);
      let tabs = await browser.tabs.query({url: browser.runtime.getURL("*")});
      browser.test.assertEq(1, tabs.length, "got one tab");
      browser.test.assertEq(tabs.length && tabs[0].id, tab.id, "got the correct tab");
      browser.test.assertEq(tabs.length && tabs[0].url, page, "got correct url in tab");
      browser.tabs.remove(tabId);
      browser.tabs.onUpdated.removeListener(onUpdated);
      browser.test.sendMessage("tabs-done");
    }
    browser.tabs.onUpdated.addListener(onUpdated);
    browser.tabs.create({url: page});
  }'''))
        extension.startup()
        self.peak_achu.send_message('extensionUrl', extension.await_message('extensionUrl'))
        extension.await_message('tabs-done')
        extension.unload()
        self.peak_achu.unload()
