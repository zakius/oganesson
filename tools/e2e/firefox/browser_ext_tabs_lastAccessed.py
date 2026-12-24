"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_lastAccessed.js.

The add-on's code is Firefox's, as it is. The two tabs open in the foreground
here, one after the other."""

import time

from extension_test_utils import JS
from firefox import head


class TabsLastAccessedTest(head.HttpsTest):

    def test_01_testLastAccessed(self):
        past = int(time.time() * 1000)

        for url in ('https://example.com/?1', 'https://example.com/?2'):
            self.open_tab(url)

        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
            },
            background=JS('''async function() {
      browser.test.onMessage.addListener(async function (msg, past) {
        let [tab1] = await browser.tabs.query({
          url: "https://example.com/?1",
        });
        let [tab2] = await browser.tabs.query({
          url: "https://example.com/?2",
        });

        browser.test.assertTrue(tab1 && tab2, "Expected tabs were found");

        let now = Date.now();

        browser.test.assertTrue(
          past <= tab1.lastAccessed,
          "lastAccessed of tab 1 is later than the test start time."
        );
        browser.test.assertTrue(
          tab1.lastAccessed < tab2.lastAccessed,
          "lastAccessed of tab 2 is later than lastAccessed of tab 1."
        );
        browser.test.assertTrue(
          tab2.lastAccessed <= now,
          "lastAccessed of tab 2 is earlier than now."
        );

        await browser.tabs.remove([tab1.id, tab2.id]);

        browser.test.notifyPass("tabs.lastAccessed");
      });
    }'''))

        extension.startup()
        extension.send_message('past', past)
        extension.await_finish('tabs.lastAccessed')
        extension.unload()
