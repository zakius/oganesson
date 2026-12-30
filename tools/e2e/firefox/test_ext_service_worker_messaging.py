"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_service_worker_messaging.js.

The add-ons' code is Firefox's. The test API of extension_test_utils.py runs
the add-on's sw.js from a worker of its own, fxtest-worker.js, so that is the
sender's URL. The sender's id is runtime.id, which stays Chromium's ID of the
add-on, not its manifest's (dubna's webextensions/README.md).

Left out: the sender's contextId and envType, Gecko's own.
"""

from extension_test_utils import JS, FirefoxTest


class ServiceWorkerMessagingTest(FirefoxTest):

    def check_page_gets(self, method, worker, page_script):
        extension = self.load_extension(
            manifest={
                'background': {'service_worker': 'sw.js'},
                'browser_specific_settings': {'gecko': {'id': '@test-messaging'}},
            },
            files={
                'sw.js': JS(worker),
                'page.html': '<!DOCTYPE html><script src="page.js"></script>',
                'page.js': JS(page_script),
            })
        extension.startup()
        extension.await_message('background-ready')

        page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        extension.await_message('page-ready')
        self.is_(page.eval('browser.runtime.id'), extension.id, 'runtime.id')
        extension.send_message(method)
        extension.await_message('page-done')
        self.browser.close_target(page)
        extension.unload()

    def test_01_runtime_send_message(self):
        self.check_page_gets('send', '''async function () {
        browser.test.onMessage.addListener(msg => {
          browser.test.assertEq("send", msg, "expected correct message");
          browser.runtime.sendMessage("hello-from-sw");
        });

        browser.test.sendMessage("background-ready");
      }''', '''function () {
        browser.runtime.onMessage.addListener((msg, sender) => {
          browser.test.assertEq(
            "hello-from-sw",
            msg,
            "expected message from service worker"
          );

          const otherProps = sender;
          browser.test.assertDeepEq(
            {
              id: browser.runtime.id,
              origin: self.origin,
              url: browser.runtime.getURL("fxtest-worker.js"),
            },
            otherProps,
            "expected correct sender props"
          );

          browser.test.sendMessage("page-done");
        });

        browser.test.sendMessage("page-ready");
      }''')

    def test_02_runtime_connect(self):
        self.check_page_gets('connect', '''async function () {
        browser.test.onMessage.addListener(msg => {
          browser.test.assertEq("connect", msg, "expected correct message");
          browser.runtime.connect();
        });

        browser.test.sendMessage("background-ready");
      }''', '''function () {
        browser.runtime.onConnect.addListener(port => {
          const otherProps = port.sender;
          browser.test.assertDeepEq(
            {
              id: browser.runtime.id,
              origin: self.origin,
              url: browser.runtime.getURL("fxtest-worker.js"),
            },
            otherProps,
            "expected correct sender props"
          );

          browser.test.sendMessage("page-done");
        });

        browser.test.sendMessage("page-ready");
      }''')
