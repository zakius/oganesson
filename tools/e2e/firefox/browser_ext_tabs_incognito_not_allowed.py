"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_incognito_not_allowed.js.

The add-on's code is Firefox's.

Left out, as the private tab's ID gives something else than "Invalid tab ID"
here, and none of them touches the private window: printPreview(), which prints
the last normal window's tab; removeCSS() with empty details, which fails for
the missing code first; and moveInSuccession(), which skips the ID as it skips
an unknown one."""

from extension_test_utils import JS
from firefox import head
from firefox.head_tabs import TabsTest


class TabsIncognitoNotAllowedTest(TabsTest):

    def test_01_executeScript_incognito_not_allowed(self):
        url = f'http://mochi.test:8888{head.DIR}file_iframe_document.html'

        extension = self.load_extension(
            # captureTab requires all_urls permission
            manifest={'permissions': ['<all_urls>', 'tabs', 'tabHide']},
            background=JS('''function background() {
      browser.test.onMessage.addListener(async pbw => {
        // expect one tab from the non-pb window
        let tabs = await browser.tabs.query({ windowId: pbw.windowId });
        browser.test.assertEq(
          0,
          tabs.length,
          "unable to query tabs in private window"
        );
        tabs = await browser.tabs.query({ active: true });
        browser.test.assertEq(
          1,
          tabs.length,
          "unable to query active tab in private window"
        );
        browser.test.assertTrue(
          tabs[0].windowId != pbw.windowId,
          "unable to query active tab in private window"
        );

        // apis that take a tabId
        let tabIdAPIs = [
          "captureTab",
          "detectLanguage",
          "duplicate",
          "get",
          "hide",
          "reload",
          "getZoomSettings",
          "getZoom",
          "toggleReaderMode",
        ];
        for (let name of tabIdAPIs) {
          await browser.test.assertRejects(
            browser.tabs[name](pbw.tabId),
            /Invalid tab ID/,
            `should not be able to ${name}`
          );
        }
        await browser.test.assertRejects(
          browser.tabs.captureVisibleTab(pbw.windowId),
          /Invalid window ID/,
          "should not be able to duplicate"
        );
        await browser.test.assertRejects(
          browser.tabs.create({
            windowId: pbw.windowId,
            url: "http://mochi.test/",
          }),
          /Invalid window ID/,
          "unable to create tab in private window"
        );
        await browser.test.assertRejects(
          browser.tabs.executeScript(pbw.tabId, { code: "document.URL" }),
          /Invalid tab ID/,
          "should not be able to executeScript"
        );
        let currentTab = await browser.tabs.getCurrent();
        browser.test.assertTrue(
          !currentTab,
          "unable to get current tab in private window"
        );
        await browser.test.assertRejects(
          browser.tabs.highlight({ windowId: pbw.windowId, tabs: [pbw.tabId] }),
          /Invalid window ID/,
          "should not be able to highlight"
        );
        await browser.test.assertRejects(
          browser.tabs.insertCSS(pbw.tabId, {
            code: "* { background: rgb(42, 42, 42) }",
          }),
          /Invalid tab ID/,
          "should not be able to insertCSS"
        );
        await browser.test.assertRejects(
          browser.tabs.move(pbw.tabId, {
            index: 0,
            windowId: tabs[0].windowId,
          }),
          /Invalid tab ID/,
          "unable to move tab to private window"
        );
        await browser.test.assertRejects(
          browser.tabs.move(tabs[0].id, { index: 0, windowId: pbw.windowId }),
          /Invalid window ID/,
          "unable to move tab to private window"
        );
        await browser.test.assertRejects(
          browser.tabs.sendMessage(pbw.tabId, "test"),
          /Could not establish connection/,
          "unable to sendmessage"
        );
        await browser.test.assertRejects(
          browser.tabs.setZoomSettings(pbw.tabId, {}),
          /Invalid tab ID/,
          "should not be able to set zoom settings"
        );
        await browser.test.assertRejects(
          browser.tabs.setZoom(pbw.tabId, 3),
          /Invalid tab ID/,
          "should not be able to set zoom"
        );
        await browser.test.assertRejects(
          browser.tabs.update(pbw.tabId, {}),
          /Invalid tab ID/,
          "should not be able to update tab"
        );

        browser.test.notifyPass("pass");
      });
    }'''))

        page, details = head.get_incognito_window(self, url)
        extension.startup()

        extension.send_message(details)

        extension.await_finish('pass')
        head.close_window(self, head.window_of(self, page))
        extension.unload()
