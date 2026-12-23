"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_dnr_other_extensions.html.

The add-ons' code is Firefox's, as it is. mochitest's hosts are local servers
here (head_mochitest.py).

Firefox's test reads from Gecko's channel of the tab's request that the add-on
blocked it (http-on-stop-request). Here the tab shows the browser's error page
instead of the site, and the server never got the request. The "tab created by
the user" is window.open() in the test's page, as in Firefox.
"""

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest
from harness import Page, wait_for


class DnrOtherExtensionsTest(MochitestTest):

    def test_01_tabs_create_can_be_redirected_by_other_dnr_extension(self):
        dnr_extension = self.load_extension(
            manifest={
                'permissions': ['declarativeNetRequestWithHostAccess'],
                # redirect action requires host permissions:
                'host_permissions': ['*://example.com/*'],
            },
            background=JS('''async function background() {
      await browser.declarativeNetRequest.updateSessionRules({
        addRules: [
          {
            id: 1,
            condition: {
              resourceTypes: ["main_frame"],
              urlFilter: "?dnr_redir_me_pls",
            },
            action: {
              type: "redirect",
              redirect: {
                transform: {
                  query: "?dnr_redir_target"
                },
              },
            },
          },
        ],
      });
      browser.test.sendMessage("dnr_registered");
    }'''))
        dnr_extension.startup()
        dnr_extension.await_message('dnr_registered')

        extension = self.load_extension(
            manifest={'permissions': ['webNavigation']},
            background=JS('''async function background() {
      async function createTabAndGetFinalUrl(url) {
        let navigationDonePromise = new Promise(resolve => {
          browser.webNavigation.onDOMContentLoaded.addListener(
            function listener(details) {
              browser.webNavigation.onDOMContentLoaded.removeListener(listener);
              resolve(details);
            },
            // All input URLs and redirection targets match this URL filter:
            { url: [{ queryPrefix: "dnr_redir_" }] }
          );
        });
        const tab = await browser.tabs.create({ url });
        browser.test.log(`Waiting for navigation done, starting from ${url}`);
        const result = await navigationDonePromise;
        browser.test.assertEq(
          tab.id,
          result.tabId,
          `Observed load completion for navigation tab with initial URL ${url}`
        );
        await browser.tabs.remove(tab.id);
        return result.url;
      }

      browser.test.assertEq(
        "https://example.com/?dnr_redir_target",
        await createTabAndGetFinalUrl("https://example.com/?dnr_redir_me_pls"),
        "DNR rule from other extension should have redirected the navigation"
      );

      browser.test.assertEq(
        "https://example.org/?dnr_redir_me_pls",
        await createTabAndGetFinalUrl("https://example.org/?dnr_redir_me_pls"),
        "DNR redirect ignored for URLs without host permission"
      );
      browser.test.sendMessage("done");
    }'''))
        extension.startup()
        extension.await_message('done')

        dnr_extension.unload()
        extension.unload()

    def test_02_tabs_create_request_domainType(self):
        def assert_blocked(msg):
            url = 'https://example.com/?try_to_block_me'
            target = wait_for(lambda: next((target for target in self.browser.targets()
                                            if target['url'].startswith(url)), None),
                              what=f'the tab at {url}')
            page = Page(target)
            try:
                wait_for(lambda: page.eval('document.readyState') == 'complete'
                         and page.eval('location.href') != 'about:blank', what='the page')
                self.is_(page.eval('location.href'), 'chrome-error://chromewebdata/', msg)
            finally:
                page.close()
            self.is_(self.https.requests.count('/'), requests, msg)
            return target

        requests = self.https.requests.count('/')
        dnr_extension = self.load_extension(
            manifest={'permissions': ['declarativeNetRequest']},
            background=JS('''async function background() {
      const {id} = browser.runtime;
      let tab;
      browser.test.onMessage.addListener(async msg => {
        switch (msg) {
          case "create_tab":
            tab = await browser.tabs.create({
              url: `https://example.com/?try_to_block_me&fromAddon=${id}`
            });
            break;
          case "remove_tab":
            await browser.tabs.remove(tab.id);
            break;
          default:
            browser.test.fail(`Got unexpected test message ${msg}`);
        }
        browser.test.sendMessage(`${msg}:done`);
      });
      await browser.declarativeNetRequest.updateSessionRules({
        addRules: [
          {
            id: 1,
            condition: {
              resourceTypes: ["main_frame"],
              urlFilter: "?try_to_block_me",
              domainType: "thirdParty"
            },
            action: {
              type: "block",
            },
          },
        ],
      });
      browser.test.sendMessage("bg:ready");
    }'''))

        tab_extension = self.load_extension(
            background=JS('''function background() {
      const {id} = browser.runtime;
      let tab;
      browser.test.onMessage.addListener(async msg => {
        switch (msg) {
          case "create_tab":
            tab = await browser.tabs.create({
              url: `https://example.com/?try_to_block_me&fromAddon=${id}`
            });
            break;
          case "remove_tab":
            await browser.tabs.remove(tab.id);
            break;
          default:
            browser.test.fail(`Got unexpected test message ${msg}`);
        }
        browser.test.sendMessage(`${msg}:done`);
      });
      browser.test.sendMessage("bg:ready");
    }'''))

        # Test tabs.create originated from the same DNR extension
        dnr_extension.startup()
        dnr_extension.await_message('bg:ready')

        dnr_extension.send_message('create_tab')
        dnr_extension.await_message('create_tab:done')
        assert_blocked('Expect tabs.create originated from DNR extension to be blocked')
        dnr_extension.send_message('remove_tab')
        dnr_extension.await_message('remove_tab:done')

        # Test tabs.create originated from another extension
        tab_extension.startup()
        tab_extension.await_message('bg:ready')

        tab_extension.send_message('create_tab')
        tab_extension.await_message('create_tab:done')
        assert_blocked('Expect tabs.create originated from other extension to be blocked')
        tab_extension.send_message('remove_tab')
        tab_extension.await_message('remove_tab:done')

        # Test tab created by the user through the Browser

        # TODO: use AppTestDelegate.openNewForegroundTab once Bug 1900831 is fixed.
        self.tab.eval('frames[0].open(`https://example.com/?try_to_block_me&fromUser`) && 0')
        target = assert_blocked('Expect tab created by the user to be blocked')
        self.browser.browser_call('Target.closeTarget', targetId=target['id'])

        dnr_extension.unload()
        tab_extension.unload()
