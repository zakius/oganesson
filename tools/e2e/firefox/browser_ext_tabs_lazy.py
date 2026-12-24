"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_lazy.js.

The add-on's code is Firefox's, as it is, with await before assertRejects(), so
that the test waits for the check. Firefox restores a session with a tab that
hasn't loaded. Here a helper add-on opens it, with discarded in tabs.create(),
and the tab's "pending" attribute is its discarded in the tabs API."""

from extension_test_utils import JS
from firefox import head


class TabsLazyTest(head.HttpsTest):

    def test_01_lazy(self):
        helper = self.load_extension(
            manifest={'permissions': ['tabs']},
            background=JS('''async () => {
      const {id} = await browser.tabs.create(
          {url: "https://example.com/", discarded: true, title: "lazy"});
      browser.test.onMessage.addListener(async () => {
        const {discarded} = await browser.tabs.get(id);
        browser.test.sendMessage("discarded", discarded);
      });
      browser.test.sendMessage("ready");
    }'''))
        helper.startup()
        helper.await_message('ready')

        def is_pending():
            helper.send_message('get')
            return helper.await_message('discarded')

        self.assertTrue(is_pending(), 'The tab is pending restore')

        extension = self.load_extension(
            manifest={'permissions': ['tabs']},
            background=JS('''async function background() {
    const [tab] = await browser.tabs.query({ url: "https://example.com/" });
    await browser.test.assertRejects(
      browser.tabs.sendMessage(tab.id, "void"),
      /Could not establish connection. Receiving end does not exist/,
      "No recievers in a tab pending restore."
    );
    browser.test.notifyPass("lazy");
  }'''))

        extension.startup()
        extension.await_finish('lazy')
        extension.unload()

        self.assertTrue(is_pending(), 'The tab is still pending restore')

        helper.unload()
