"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_webnavigation_incognito.html.

The add-ons' code is Firefox's, as it is."""

from extension_test_utils import JS
from firefox import head_webNavigation


class WebNavigationIncognitoTest(head_webNavigation.MochitestTest):

    def test_01_webnav_test_incognito(self):
        # Monitor will fail if it gets any event.
        monitor = self.load_extension(
            manifest={
                'permissions': ['webNavigation', '*://mochi.test/*'],
            },
            background=JS('''function background() {
      const EVENTS = [
        "onTabReplaced",
        "onBeforeNavigate",
        "onCommitted",
        "onDOMContentLoaded",
        "onCompleted",
        "onErrorOccurred",
        "onReferenceFragmentUpdated",
        "onHistoryStateUpdated",
      ];

      function onEvent(event, details) {
        browser.test.fail(`not_allowed - Got ${event} ${details.url} ${details.frameId} ${details.parentFrameId}`);
      }

      let listeners = {};
      for (let event of EVENTS) {
        listeners[event] = onEvent.bind(null, event);
        browser.webNavigation[event].addListener(listeners[event]);
      }

      browser.test.onMessage.addListener(async (message, tabId) => {
        // try to access the private window
        await browser.test.assertRejects(browser.webNavigation.getAllFrames({tabId}),
                                         /Invalid tab ID/,
                                         "should not be able to get incognito frames");
        await browser.test.assertRejects(browser.webNavigation.getFrame({tabId, frameId: 0}),
                                         /Invalid tab ID/,
                                         "should not be able to get incognito frames");
        browser.test.notifyPass("completed");
      });
    }'''))

        # extension loads a private window and waits for the onCompleted event.
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={
                'permissions': ['tabs', 'webNavigation', '*://mochi.test/*'],
            },
            background=JS('''async function background() {
      const BASE = "http://mochi.test:8888/tests/toolkit/components/extensions/test/mochitest";
      const url = BASE + "/file_WebNavigation_page1.html";
      let window;

      browser.webNavigation.onCompleted.addListener(async (details) => {
        if (details.url !== url) {
          return;
        }
        browser.test.log(`spanning - Got onCompleted ${details.url} ${details.frameId} ${details.parentFrameId}`);
        browser.test.sendMessage("completed");
      });
      browser.test.onMessage.addListener(async () => {
        await browser.windows.remove(window.id);
        browser.test.notifyPass("done");
      });
      window = await browser.windows.create({url, incognito: true});
      let tabs = await browser.tabs.query({active: true, windowId: window.id});
      browser.test.sendMessage("tabId", tabs[0].id);
    }'''))

        monitor.startup()
        extension.startup()

        extension.await_message('completed')
        tab_id = extension.await_message('tabId')

        monitor.send_message('tab', tab_id)
        monitor.await_finish('completed')

        extension.send_message('close')
        extension.await_finish('done')

        extension.unload()
        monitor.unload()
