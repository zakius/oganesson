"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_discard.js.

The add-ons' code is Firefox's, but for two messages in the second task that
find a tab and read its tab.discarded, which stands for the tab's
"discarded" attribute here. Left out: the "discarded-skip-on-close"
attribute, a Gecko internal."""

from extension_test_utils import JS, FirefoxTest
from harness import Page

HTML = {'Content-Type': 'text/html'}
URL = 'http://example.com/'


class TabsDiscardTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/': (200, HTML, b'<!DOCTYPE html><title>mochitest index /</title><p>index')}
    # Chromium's HTTPS-Upgrades would try https://example.com/ first.
    prefs = {'https_upgrades': {'policy': {'upgrades_enabled': False}}}

    def test_01_discarded(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
            },
            background=JS('''async function() {
      let tabs = await browser.tabs.query({ currentWindow: true });
      tabs.sort((tab1, tab2) => tab1.index - tab2.index);

      async function finishTest() {
        try {
          await browser.tabs.discard(tabs[0].id);
          await browser.tabs.discard(tabs[2].id);
          browser.test.succeed(
            "attempting to discard an already discarded tab or the active tab should not throw error"
          );
        } catch (e) {
          browser.test.fail(
            "attempting to discard an already discarded tab or the active tab should not throw error"
          );
        }
        let discardedTab = await browser.tabs.get(tabs[2].id);
        browser.test.assertEq(
          false,
          discardedTab.discarded,
          "attempting to discard the active tab should not have succeeded"
        );

        await browser.test.assertRejects(
          browser.tabs.discard(999999999),
          /Invalid tab ID/,
          "attempt to discard invalid tabId should throw"
        );
        await browser.test.assertRejects(
          browser.tabs.discard([999999999, tabs[1].id]),
          /Invalid tab ID/,
          "attempt to discard a valid and invalid tabId should throw"
        );
        discardedTab = await browser.tabs.get(tabs[1].id);
        browser.test.assertEq(
          false,
          discardedTab.discarded,
          "tab is still not discarded"
        );

        browser.test.notifyPass("test-finished");
      }

      browser.tabs.onUpdated.addListener(async function (tabId, updatedInfo) {
        if ("discarded" in updatedInfo) {
          browser.test.assertEq(
            tabId,
            tabs[0].id,
            "discarding tab triggered onUpdated"
          );
          let discardedTab = await browser.tabs.get(tabs[0].id);
          browser.test.assertEq(
            true,
            discardedTab.discarded,
            "discarded tab discard property"
          );

          await finishTest();
        }
      });

      browser.tabs.discard(tabs[0].id);
    }'''))

        first = Page(next(t for t in self.browser.targets() if t['type'] == 'page'))
        self.load_url(first, URL)
        tab1 = self.open_tab(URL)
        tab2 = self.open_tab(URL)

        extension.startup()

        extension.await_finish('test-finished')
        extension.unload()

        self.browser.close_target(tab1)
        self.browser.close_target(tab2)

    def test_02_discarded_attributes(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
            },
            background=JS('''function() {
      browser.test.onMessage.addListener(async (msg, tabId) => {
        if (msg === "discard") {
          await browser.tabs.discard(tabId);
        } else if (msg === "discarded") {
          browser.test.sendMessage("discarded", (await browser.tabs.get(tabId)).discarded);
          return;
        } else if (msg === "tabs") {
          browser.test.sendMessage("tabs", await browser.tabs.query({}));
          return;
        } else {
          browser.test.fail(`Unexpected message received: ${msg}`);
        }
        browser.test.sendMessage("done");
      });
      browser.test.sendMessage("ready");
    }'''))

        # addTab() opens a tab in the background: another one opens after it.
        discarded_tab = self.open_tab(f'{URL}?discarded')
        active_tab = self.open_tab(URL)

        extension.startup()
        extension.await_message('ready')

        extension.send_message('tabs')
        tab_id = next(tab['id'] for tab in extension.await_message('tabs')
                      if tab['url'] == f'{URL}?discarded')

        def discarded():
            extension.send_message('discarded', tab_id)
            return extension.await_message('discarded')

        self.is_(discarded(), False, 'Tab should not have discarded attribute')

        extension.send_message('discard', tab_id)
        extension.await_message('done')

        self.is_(discarded(), True, 'Tab should have discarded attribute')

        extension.unload()

        self.browser.close_target(discarded_tab)
        self.browser.close_target(active_tab)
