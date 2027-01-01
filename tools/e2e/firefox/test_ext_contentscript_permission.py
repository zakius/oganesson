"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_contentscript_permission.html.

Gecko exposes mozAddonManager on example.com with a testing pref, which
protects it as addons.mozilla.org is. Use that site itself for the second
navigation. Both pages come from the local HTTPS server."""

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest


class ContentScriptPermissionTest(MochitestTest):
    https_hosts = ('example.com', 'addons.mozilla.org')

    def test_contentscript(self):
        extension = self.load_extension(
            manifest={'permissions': ['<all_urls>']},
            background=JS('''function background() {
    browser.test.onMessage.addListener(async url => {
      let tab = await browser.tabs.create({url});

      let executed = true;
      try {
        await browser.tabs.executeScript(tab.id, {code: "true;"});
      } catch (e) {
        executed = false;
      }

      await browser.tabs.remove([tab.id]);
      browser.test.sendMessage("executed", executed);
    });
  }'''))
        extension.startup()
        extension.send_message('https://example.com')
        self.assertTrue(extension.await_message('executed'), 'Can run on a normal page')
        extension.send_message('https://addons.mozilla.org')
        self.assertFalse(extension.await_message('executed'), 'Cannot run on the store')
        extension.unload()
