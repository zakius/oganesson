"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_attention.js.

The add-on's code is Firefox's, as it is. The port lets go of the tabs before
the add-on opens its dialog: Chromium shows the dialog of a background tab at
once while DevTools is attached to the tab."""

from extension_test_utils import JS
from firefox.head_tabs import TabsTest


class TabsAttentionTest(TabsTest):

    def test_01_tabs_attention(self):
        for url in ('http://example.com/?2', 'http://example.com/?1'):
            self.open_foreground_tab(url).close()

        self.run_background(JS('''async function () {
      function onActive(tabId, changeInfo, tab) {
        browser.test.assertFalse(
          changeInfo.attention,
          "changeInfo.attention should be false"
        );
        browser.test.assertFalse(
          tab.attention,
          "tab.attention should be false"
        );
        browser.test.assertTrue(tab.active, "tab.active should be true");
        browser.test.notifyPass("tabsAttention");
      }

      function onUpdated(tabId, changeInfo, tab) {
        browser.test.assertTrue(
          changeInfo.attention,
          "changeInfo.attention should be true"
        );
        browser.test.assertTrue(tab.attention, "tab.attention should be true");
        browser.tabs.onUpdated.removeListener(onUpdated);
        browser.tabs.onUpdated.addListener(onActive);
        browser.tabs.update(tabId, { active: true });
      }

      browser.tabs.onUpdated.addListener(onUpdated, {
        properties: ["attention"],
      });
      const tabs = await browser.tabs.query({ index: 1 });
      browser.tabs.executeScript(tabs[0].id, {
        code: `alert("tab attention")`,
      });
    }'''), finish='tabsAttention',
            permissions=['tabs', 'http://example.com/*'])
