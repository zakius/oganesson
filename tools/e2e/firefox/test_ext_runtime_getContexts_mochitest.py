"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_runtime_getContexts.html.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest
from firefox.head_pageAction import popup_view
from harness import wait_for

GENERIC_CHECKER = JS(r'''function genericChecker() {
  const params = new URLSearchParams(window.location.search);
  const kind = params.get("kind");
  const createdTabIds = [];

  browser.test.onMessage.addListener(async (msg, data) => {
    if (msg == `${kind}-test-get-contexts`) {
      try {
        const { bgPartialContext, tabPartialContext, popupPartialContext } = data;
        const result = await browser.runtime.getContexts({});
        browser.test.assertEq(3, result.length, "Expect 3 extension contexts to be found");

        const bgContext = result.find(it => it.contextType === browser.runtime.ContextType.BACKGROUND);
        const tabContext = result.find(it => it.documentUrl.endsWith("kind=tab"));
        const popupContext = result.find(it => it.documentUrl.endsWith("kind=action"));

        browser.test.assertEq(window.location.href, bgContext.documentUrl, "background context has the expected documentUrl");
        browser.test.assertEq(-1, bgContext.windowId, "background context has the expected windowId");
        browser.test.assertEq(-1, bgContext.tabId, "background context has the expected tabId");
        browser.test.assertEq(0, bgContext.frameId, "background context has the expected (top level) frameId");
        browser.test.assertEq(bgPartialContext.documentId, bgContext.documentId, "background context has the expected documentId");

        browser.test.assertEq("TAB", tabContext.contextType, "Got expected tab context type");
        browser.test.assertTrue(
          typeof tabContext.windowId === "number" && tabContext.windowId > 0,
          "Got expected windowId on tab context"
        );
        browser.test.assertTrue(
          typeof tabContext.windowId === "number" && tabContext.tabId > 0,
          "Got expected tabId on tab context"
        );
        browser.test.assertEq(0, tabContext.frameId, "tab context has the expected (top level) frameId");
        browser.test.assertEq(tabPartialContext.documentId, tabContext.documentId, "tab context has the expected documentId");
        browser.test.assertEq(
          tabContext.windowId,
          popupContext.windowId,
          "Popup and tab expected to have the same windowId"
        );
        browser.test.assertEq(-1, popupContext.tabId, "popup context has the expected tabId");
        browser.test.assertEq(0, popupContext.frameId, "popup context has the expected (top level) frameId");
        browser.test.assertEq("POPUP", popupContext.contextType, "Got expected popup context type");
        browser.test.assertEq(popupPartialContext.documentId, popupContext.documentId, "popup context has the expected documentId");

        browser.test.sendMessage(`${msg}:done`);
      } catch (err) {
        browser.test.fail(`broser.runtime.getContexts call rejected: ${err}`);
        browser.test.sendMessage(`${msg}:done`);
      }
    } else if (msg == `${kind}-open-tab`) {
      const tab = await browser.tabs.create({ url: "/page.html?kind=tab" });
      createdTabIds.push(tab.id);
    } else if (msg == `${kind}-close-tabs`) {
      await browser.tabs.remove(createdTabIds);
      browser.test.sendMessage(`${msg}:done`);
    }
  });

  browser.test.log(`${kind} extension page loaded`);
  // Collect a part of the context that runtime.getContexts() is expected to
  // return, that can only be meaningfull computed here in the page itself.
  const thisPartialContext = {
    documentId: browser.runtime.getDocumentId(window),
  };
  browser.test.sendMessage(`${kind}-loaded`, thisPartialContext);
}''')

PAGE_HTML = '''
      <!DOCTYPE html>
      <html>
      <head><meta charset="utf-8"></head>
      <body>
      <script src="page.js"></script>
      </body>
      </html>
      '''


class RuntimeGetContextsMochitest(MochitestTest):

    # The runtime.getContexts() API is already tested in xpcshell tests:
    # toolkit/components/extensions/test/xpcshell/test_ext_runtime_getContexts.js
    # However, some properties require a full browser and are tested here. This
    # includes: extension popup browser, windowId, tabId.
    def test_01_runtime_getContexts(self):
        extension = self.load_extension(
            use_addon_manager='temporary',
            incognito_override='spanning',
            manifest={
                'manifest_version': 3,
                'browser_specific_settings': {'gecko': {'id': 'runtime-getContexts@mochitest'}},

                'action': {
                    'default_popup': 'page.html?kind=action',
                    'default_area': 'navbar',
                },

                'background': {
                    'page': 'page.html?kind=background',
                },
            },
            files={
                'page.html': PAGE_HTML,
                'page.js': GENERIC_CHECKER,
            })

        extension.startup()
        bg_partial_context = extension.await_message('background-loaded')

        extension.send_message('background-open-tab')
        tab_partial_context = extension.await_message('tab-loaded')

        tab = self.browser.page(f'chrome-extension://{extension.id}/page.html?kind=tab')
        self.click_browser_action(extension, tab)
        popup_partial_context = extension.await_message('action-loaded')

        extension.send_message('background-test-get-contexts', {
            'bgPartialContext': bg_partial_context,
            'tabPartialContext': tab_partial_context,
            'popupPartialContext': popup_partial_context,
        })
        extension.await_message('background-test-get-contexts:done')

        # Close popup window.
        self.browser.close_target(
            self.browser.page(f'chrome-extension://{extension.id}/page.html?kind=action'))
        wait_for(lambda: popup_view(self) is None, what='the popup to close')

        # Close extension page tabs.
        extension.send_message('background-close-tabs')
        extension.await_message('background-close-tabs:done')

        extension.unload()
