"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_userScripts_execute_injectImmediately.html.

The add-ons' code is Firefox's, as it is. https://test1.example.com/ is a
local server here (head_mochitest.py), which slows file_slowed_document.sjs as
Firefox's does. The user turns on "Allow User Scripts" first
(head_userScripts.py).
"""

from extension_test_utils import JS
from firefox.head_mochitest import MOCHITEST_HOST_PERMISSIONS, MochitestTest
from firefox.head_userScripts import load_user_scripts_extension


class UserScriptsExecuteInjectImmediatelyTest(MochitestTest):

    def verify_execute_inject_immediately(self, when_document_idle):
        extension = load_user_scripts_extension(self, {
            'host_permissions': [
                *MOCHITEST_HOST_PERMISSIONS,
                # Used in `file_contains_iframe.html`
                'https://example.org/',
            ],
            'granted_host_permissions': True,
        }, background=JS(r'''async function background() {
      const msgPromise = new Promise((resolve, reject) =>
        browser.test.onMessage.addListener((msg, opts) => {
          if (msg === "execute") {
            return resolve(opts);
          }
          reject("invalid message received");
        })
      );

      browser.test.sendMessage("bgpage:ready");

      const { whenDocumentIdle } = await msgPromise;

      await new Promise(resolve => {
        browser.test.withHandlingUserInput(() => {
          resolve(
            browser.permissions.request({ permissions: ["userScripts"] })
          );
        });
      });

      const tabs = await browser.tabs.query({ active: true });
      const tabId = tabs[0].id;

      let onUpdatedPromise = (tabId, url, status) => {
        return new Promise(resolve => {
          browser.tabs.onUpdated.addListener(
            function listener(_, changed, tab) {
              if (
                tabId == tab.id &&
                changed.status == status &&
                tab.url == url
              ) {
                browser.tabs.onUpdated.removeListener(listener);
                resolve();
              }
            }
          );
        });
      };

      const url = [
        "https://test1.example.com/tests/toolkit/components/extensions/test/mochitest/",
        `file_slowed_document.sjs?with-iframe&r=${Math.random()}`,
      ].join("");

      const loadingPromise = onUpdatedPromise(tabId, url, "loading");
      const completePromise = onUpdatedPromise(tabId, url, "complete");

      await browser.tabs.update(tabId, { url });

      await loadingPromise;
      if (whenDocumentIdle) {
        await completePromise;
      }

      const js = [
        {
          code: `
          window.counter ??= 0;
          ++window.counter;
        `,
        },
      ];

      const results = await Promise.all([
        // onLoading: 1 / onIdle: 1
        browser.userScripts.execute({
          target: { tabId },
          js,
          injectImmediately: true,
        }),
        // onLoading: 3 / onIdle: 2
        browser.userScripts.execute({
          target: { tabId },
          js,
          injectImmediately: false,
        }),
        // onLoading: 4 / onIdle: 3
        browser.userScripts.execute({
          target: { tabId },
          js,
          // `injectImmediately` is `false` by default
        }),
        // onLoading: 2 / onIdle: 4
        browser.userScripts.execute({
          target: { tabId },
          js,
          injectImmediately: true,
        }),
        // onLoading: 5 / onIdle: 5
        browser.userScripts.execute({
          target: { tabId },
          js,
          injectImmediately: false,
        }),
      ]);
      browser.test.assertEq(
        5,
        results.length,
        "got expected number of results"
      );

      browser.test.assertEq(
        whenDocumentIdle ? "1 2 3 4 5" : "1 3 4 2 5",
        results.map(res => res[0].result).join(" "),
        `got expected results: ${JSON.stringify(results)}`
      );

      if (!whenDocumentIdle) {
        await completePromise;
      }

      browser.test.notifyPass("execute-script");
    }'''))

        tab = self.open_tab('https://test1.example.com/')

        extension.startup()
        extension.await_message('bgpage:ready')
        extension.send_message('execute', {'whenDocumentIdle': when_document_idle})
        extension.await_finish('execute-script')
        extension.unload()

        self.browser.close_target(tab)

    def test_01_execute_injectImmediately(self):
        self.verify_execute_inject_immediately(False)

    def test_02_execute_injectImmediately_after_document_idle(self):
        self.verify_execute_inject_immediately(True)
