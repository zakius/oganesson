"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_create_url.js.

The add-ons' code is Firefox's. This browser's new windows and new tabs show
chrome://newtab/, also private ones, where Firefox has about:home, about:newtab
and about:privatebrowsing.

Left out: the start with several homepages, with every window private and with
no private windows, which are Firefox's prefs and its policy."""

from extension_test_utils import JS
from firefox.head_tabs import TabsTest
from harness import Page, wait_for

NEW_TAB = 'chrome://newtab/'


class TabsCreateUrlTest(TabsTest):

    def test_01_urlbar_focus(self):
        extension = self.load_extension(background=JS('''function background() {
      browser.tabs.onUpdated.addListener(function onUpdated(_, info, tab) {
        if (info.status === "complete" && tab.url !== "about:blank") {
          browser.test.sendMessage("complete");
          browser.tabs.onUpdated.removeListener(onUpdated);
        }
      });
      browser.test.onMessage.addListener(async (cmd, ...args) => {
        const result = await browser.tabs[cmd](...args);
        browser.test.sendMessage("result", result);
      });
    }'''))

        extension.startup()

        # Test content is focused after opening a regular url
        extension.send_message('create', {'url': 'https://example.com'})
        tab1 = extension.await_message('result')
        extension.await_message('complete')

        page = Page(next(target for target in self.browser.targets()
                         if target['url'] == 'https://example.com/'))
        wait_for(lambda: page.eval('document.hasFocus()'),
                 what='the content to have the focus after opening a web page')

        extension.send_message('remove', tab1['id'])
        extension.await_message('result')

        # Test urlbar is focused after opening an empty tab
        extension.send_message('create', {})
        tab2 = extension.await_message('result')

        # What the user types shows the location bar's suggestions.
        self.browser.wait_view('LocationBarView')
        self.browser.xdotool('type', 'example')
        self.browser.wait_view('OmniboxResultView')

        extension.send_message('remove', tab2['id'])
        extension.await_message('result')

        extension.unload()

    def test_02_default_url(self):
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={'permissions': ['tabs']},
            background=JS('''function background() {
      function promiseNonBlankTab() {
        return new Promise(resolve => {
          browser.tabs.onUpdated.addListener(
            function listener(tabId, changeInfo, tab) {
              if (
                changeInfo.status === "complete" &&
                tab.url !== "about:blank"
              ) {
                browser.tabs.onUpdated.removeListener(listener);
                resolve(tab);
              }
            }
          );
        });
      }

      browser.test.onMessage.addListener(
        async (msg, { incognito, expectedNewWindowUrl, expectedNewTabUrl }) => {
          browser.test.assertEq(
            "start",
            msg,
            `Start test, incognito=${incognito}`
          );

          let tabPromise = promiseNonBlankTab();
          let win;
          try {
            win = await browser.windows.create({ incognito });
            browser.test.assertEq(
              1,
              win.tabs.length,
              "Expected one tab in the new window."
            );
          } catch (e) {
            browser.test.assertEq(
              expectedNewWindowUrl,
              e.message,
              "Expected error"
            );
            browser.test.sendMessage("done");
            return;
          }
          let tab = await tabPromise;
          browser.test.assertEq(
            expectedNewWindowUrl,
            tab.url,
            "Expected default URL of new window"
          );

          tabPromise = promiseNonBlankTab();
          await browser.tabs.create({ windowId: win.id });
          tab = await tabPromise;
          browser.test.assertEq(
            expectedNewTabUrl,
            tab.url,
            "Expected default URL of new tab"
          );

          await browser.windows.remove(win.id);
          browser.test.sendMessage("done");
        }
      );
    }'''))

        extension.startup()

        for incognito in False, True:
            extension.send_message('start', {
                'incognito': incognito,
                'expectedNewWindowUrl': NEW_TAB,
                'expectedNewTabUrl': NEW_TAB,
            })
            extension.await_message('done')

        extension.unload()
