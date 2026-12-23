"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_action_popup_allowed_urls.js.

The add-ons' code is Firefox's, as it is. An add-on's own address is
chrome-extension://<id>/ here, where Firefox has moz-extension://<uuid>/.
"""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS('''function background() {
      browser.test.onMessage.addListener(async (msg, ...args) => {
        if (msg === "set-popup") {
          const apiNs = args[0];
          const popupOptions = args[1];
          if (apiNs === "pageAction") {
            popupOptions.tabId = (
              await browser.tabs.query({ active: true })
            )[0].id;
          }

          let error;
          try {
            await browser[apiNs].setPopup(popupOptions);
          } catch (err) {
            error = err;
          }
          browser.test.sendMessage("set-popup:done", {
            error: error && String(error),
          });
          return;
        }

        browser.test.fail(`Unexpected test message: ${msg}`);
      });
    }''')

# The action's namespace, the manifest's version and key.
MV3_ACTION = ('action', {'manifest_version': 3, 'action': {}})
MV3_PAGE_ACTION = ('pageAction', {'manifest_version': 3, 'page_action': {}})
MV2_BROWSER_ACTION = ('browserAction', {'manifest_version': 2, 'browser_action': {}})
MV2_PAGE_ACTION = ('pageAction', {'manifest_version': 2, 'page_action': {}})


class ActionPopupAllowedUrlsTest(FirefoxTest):

    def test_actions_setPopup_allowed_urls(self):
        other_extension = self.load_extension()
        other_extension.startup()

        web_page = 'https://example.com'
        other_page = f'chrome-extension://{other_extension.id}/page.html'

        def own_page(extension):
            return f'chrome-extension://{extension.id}/page.html'

        test_cases = [
            # https urls are disallowed on mv3 but currently allowed on mv2.
            (*MV3_ACTION, web_page, True),
            (*MV3_PAGE_ACTION, web_page, True),
            (*MV2_BROWSER_ACTION, web_page, False),
            (*MV2_PAGE_ACTION, web_page, False),
            # absolute moz-extension url from same extension expected to be allowed in MV3 and MV2.
            (*MV3_ACTION, own_page, False),
            ('browserAction', {'manifest_version': 2, 'browser_action': {'default_popup': 'popup.html'}},
             own_page, False),
            (*MV3_PAGE_ACTION, own_page, False),
            (*MV2_PAGE_ACTION, own_page, False),
            # absolute moz-extension url from other extensions expected to be disallowed in MV3 and MV2.
            (*MV3_ACTION, other_page, True),
            (*MV2_BROWSER_ACTION, other_page, True),
            (*MV3_PAGE_ACTION, other_page, True),
            (*MV2_PAGE_ACTION, other_page, True),
            # Empty url should also be allowed (as it resets the popup url currently set).
            (*MV3_ACTION, None, False),
            (*MV2_BROWSER_ACTION, None, False),
            (*MV3_PAGE_ACTION, None, False),
            (*MV2_PAGE_ACTION, None, False),
        ]

        for api, manifest, popup_url, disallowed in test_cases:
            extension = self.load_extension(manifest=manifest, background=BACKGROUND)
            extension.startup()
            popup = popup_url(extension) if callable(popup_url) else popup_url
            extension.send_message('set-popup', api, {'popup': popup})
            error = extension.await_message('set-popup:done').get('error')
            what = f'{api}.setPopup({popup}) on manifest_version {manifest["manifest_version"]}'
            if disallowed:
                self.check(f'Access denied for URL {popup}' in (error or ''),
                           f'Got expected error for {what}: {error}')
            else:
                self.is_(error, None, f'{what} is allowed')
            extension.unload()

        other_extension.unload()
