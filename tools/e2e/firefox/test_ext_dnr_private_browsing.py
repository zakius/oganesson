"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_dnr_private_browsing.js.

The add-ons' code is Firefox's, as it is. createHttpServer() is the class's
server. A content page with privateBrowsing is a tab of a new private window.

Chromium doesn't show an add-on's page in a private window's tab, since the
add-on runs once, in the normal profile. testMatchOutcome_unaffected_by_privateBrowsing
opens its page in a normal tab, without the check that the page is private: what
is left is that testMatchOutcome() gives the rules of an add-on that private
windows don't have.
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head
from firefox.head_dnr import CORS


class DnrPrivateBrowsingTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/': (200, CORS, b'')}

    def load_content_page(self, url, private_browsing):
        if not private_browsing:
            return self.open_tab(url)
        page = head.open_private_window(self)
        self.load_url(page, url)
        return page

    def start_dnr_extension(self, private_browsing_allowed):
        extension = self.load_extension(
            incognito_override='spanning' if private_browsing_allowed else None,
            background=JS('''async function background() {
      await browser.declarativeNetRequest.updateSessionRules({
        addRules: [{ id: 1, condition: {}, action: { type: "block" } }],
      });
      browser.test.sendMessage("dnr_registered");
    }'''),
            manifest={
                'manifest_version': 3,
                'permissions': ['declarativeNetRequest'],
                'browser_specific_settings': {'gecko': {'id': '@dnr-ext'}},
            })
        extension.startup()
        extension.await_message('dnr_registered')
        return extension

    def is_matched_by_dnr(self, private_browsing):
        content_page = self.load_content_page('http://example.com/?page', private_browsing)
        was_request_blocked = content_page.eval("""(async () => {
            try {
                await fetch("http://example.com/?fetch");
                return false;
            } catch (e) {
                // Request blocked by DNR rule from startDNRExtension().
                return true;
            }
        })()""")
        self.browser.close_target(content_page)
        return was_request_blocked

    def test_01_private_browsing_not_allowed_by_default(self):
        extension = self.start_dnr_extension(private_browsing_allowed=False)
        self.is_(self.is_matched_by_dnr(False), True, 'DNR applies to non-private browsing requests by default')
        self.is_(self.is_matched_by_dnr(True), False, 'DNR not applied to private browsing requests by default')
        extension.unload()

    def test_02_private_browsing_allowed(self):
        extension = self.start_dnr_extension(private_browsing_allowed=True)
        self.is_(self.is_matched_by_dnr(False), True, 'DNR applies to non-private requests regardless of privateBrowsingAllowed')
        self.is_(self.is_matched_by_dnr(True), True, 'DNR applied to private browsing requests when privateBrowsingAllowed')
        extension.unload()

    def test_03_testMatchOutcome_unaffected_by_privateBrowsing(self):
        extension_without_private_browsing_allowed = self.start_dnr_extension(private_browsing_allowed=False)
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={
                'manifest_version': 3,
                'permissions': ['declarativeNetRequest', 'declarativeNetRequestFeedback'],
            },
            files={
                'page.html': '<!DOCTYPE html><script src="page.js"></script>',
                'page.js': JS('''async () => {
          browser.test.assertDeepEq(
            {
              matchedRules: [
                { ruleId: 1, rulesetId: "_session", extensionId: "@dnr-ext" },
              ],
            },
            // testMatchOutcome does not offer a way to specify the private
            // browsing mode of a request. Confirm that testMatchOutcome always
            // simulates requests in normal private browsing mode.
            await browser.declarativeNetRequest.testMatchOutcome(
              { url: "http://example.com/?simulated_request", type: "image" },
              { includeOtherExtensions: true }
            ),
            "testMatchOutcome includes DNR from extensions without pbm access"
          );
          browser.test.sendMessage("done");
        }'''),
            })
        extension.startup()
        content_page = self.load_content_page(f'chrome-extension://{extension.id}/page.html', False)
        extension.await_message('done')
        self.browser.close_target(content_page)
        extension.unload()
        extension_without_private_browsing_allowed.unload()
