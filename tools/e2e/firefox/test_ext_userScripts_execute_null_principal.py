"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_userScripts_execute_null_principal.html.

The add-ons' code is Firefox's, as it is. https://example.com/ is a local
server here, and clickBrowserAction() a real click on the add-on's toolbar
button (head_mochitest.py). The button has no popup, so there is none to
close. The user turns on "Allow User Scripts" first (head_userScripts.py).
"""

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest
from firefox.head_userScripts import load_user_scripts_extension

PAGE = 'https://example.com/tests/toolkit/components/extensions/test/mochitest/file_with_iframe_sandbox.html'


class UserScriptsExecuteNullPrincipalTest(MochitestTest):

    def test_01_execute_with_sandboxed_iframes(self):
        extension = load_user_scripts_extension(self, {
            'host_permissions': ['https://example.com/*'],
            'granted_host_permissions': True,
        }, background=JS(r'''async function background() {
      const tabs = await browser.tabs.query({ active: true });
      browser.test.assertEq(1, tabs.length, "expected 1 tab");

      await new Promise(resolve => {
        browser.test.withHandlingUserInput(() => {
          resolve(
            browser.permissions.request({ permissions: ["userScripts"] })
          );
        });
      });

      let results = await browser.userScripts.execute({
        target: { tabId: tabs[0].id, allFrames: true },
        js: [
          {
            code: `
            let frameDepth = 0;
            for (let w = window; w !== top; w = w.parent) {
              frameDepth++;
            }
            ({ frameDepth, origin, url: document.URL });
          `,
          },
        ],
      });
      results.sort((a, b) => a.result?.frameDepth - b.result?.frameDepth);
      results = results.map((r, i) => {
        browser.test.assertDeepEq(undefined, r.error, `No error at ${i}`);
        return r.result;
      });

      browser.test.assertDeepEq(
        [
          {
            frameDepth: 0,
            origin: "https://example.com",
            url: "https://example.com/tests/toolkit/components/extensions/test/mochitest/file_with_iframe_sandbox.html",
          },
          {
            frameDepth: 1,
            origin: "null",
            url: "about:srcdoc",
          },
          {
            frameDepth: 2,
            origin: "null",
            url: "data:text/html,<iframe sandbox></iframe>",
          },
          {
            frameDepth: 3,
            origin: "null",
            url: "about:blank",
          },
        ],
        results,
        "expected origins and URLs in frames"
      );

      browser.test.notifyPass("execute-script");
    }'''))

        tab = self.open_tab(PAGE)

        extension.startup()
        extension.await_finish('execute-script')
        extension.unload()

        self.browser.close_target(tab)

    def test_02_activeTab_execute_sandboxed_iframes(self):
        extension = load_user_scripts_extension(self, {
            'action': {},
            'permissions': ['activeTab'],
        }, background=JS(r'''function background() {
      browser.action.onClicked.addListener(async tab => {
        await new Promise(resolve => {
          browser.test.withHandlingUserInput(() => {
            resolve(
              browser.permissions.request({ permissions: ["userScripts"] })
            );
          });
        });

        let results = await browser.userScripts.execute({
          target: { tabId: tab.id, allFrames: true },
          js: [
            {
              code: `
              let frameDepth = 0;
              for (let w = window; w !== top; w = w.parent) {
                frameDepth++;
              }
              ({ frameDepth, origin, url: document.URL });
            `,
            },
          ],
        });
        results.sort((a, b) => a.result?.frameDepth - b.result?.frameDepth);
        results = results.map((r, i) => {
          browser.test.assertDeepEq(undefined, r.error, `No error at ${i}`);
          return r.result;
        });

        // All frames have an opaque origin, and are thus not same-origin to
        // the top. In MV3, activeTab only grants access to same-origin
        // frames.
        browser.test.assertDeepEq(
          [
            {
              frameDepth: 0,
              origin: "https://example.com",
              url: "https://example.com/tests/toolkit/components/extensions/test/mochitest/file_with_iframe_sandbox.html",
            },
          ],
          results,
          "activeTab excludes sandboxed, cross-origin frames"
        );

        browser.test.notifyPass("execute-script");
      });
    }'''))

        tab = self.open_tab(PAGE)

        extension.startup()
        self.click_browser_action(extension, tab)
        extension.await_finish('execute-script')
        extension.unload()

        self.browser.close_target(tab)
