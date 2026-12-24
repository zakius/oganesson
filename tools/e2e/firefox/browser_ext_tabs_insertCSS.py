"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_insertCSS.js.

The add-ons' code is Firefox's, as it is. Left out: the counts of Firefox's
message managers and of MessageChannel's responses, and the console check for
errors of nsIDOMWindowUtils.removeSheet, all Gecko's."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_tab_pages
from harness import wait_for


class TabsInsertCSSTest(FirefoxTest):
    hosts = head_tab_pages.HOSTS
    routes = head_tab_pages.ROUTES

    def test_01_testExecuteScript(self):
        tab = self.open_tab('http://mochi.test:8888/')

        extension = self.load_extension(
            manifest={
                'permissions': ['http://mochi.test/'],
            },
            background=JS('''async function background() {
    let tasks = [
      {
        background: "rgba(0, 0, 0, 0)",
        foreground: "rgb(0, 113, 4)",
        promise: () => {
          return browser.tabs.insertCSS({
            file: "file2.css",
          });
        },
      },
      {
        background: "rgb(42, 42, 42)",
        foreground: "rgb(0, 113, 4)",
        promise: () => {
          return browser.tabs.insertCSS({
            code: "* { background: rgb(42, 42, 42) }",
          });
        },
      },
      {
        background: "rgb(43, 43, 43)",
        foreground: "rgb(0, 113, 4)",
        promise: () => {
          return browser.tabs
            .insertCSS({
              code: "* { background: rgb(100, 100, 100) !important }",
              cssOrigin: "author",
            })
            .then(() =>
              browser.tabs.insertCSS({
                code: "* { background: rgb(43, 43, 43) !important }",
                cssOrigin: "author",
              })
            );
        },
      },
      {
        background: "rgb(100, 100, 100)",
        foreground: "rgb(0, 113, 4)",
        promise: () => {
          // User has higher importance
          return browser.tabs
            .insertCSS({
              code: "* { background: rgb(100, 100, 100) !important }",
              cssOrigin: "user",
            })
            .then(() =>
              browser.tabs.insertCSS({
                code: "* { background: rgb(44, 44, 44) !important }",
                cssOrigin: "author",
              })
            );
        },
      },
    ];

    function checkCSS() {
      let computedStyle = window.getComputedStyle(document.body);
      return [computedStyle.backgroundColor, computedStyle.color];
    }

    try {
      for (let { promise, background, foreground } of tasks) {
        let result = await promise();

        browser.test.assertEq(undefined, result, "Expected callback result");

        [result] = await browser.tabs.executeScript({
          code: `(${checkCSS})()`,
        });

        browser.test.assertEq(
          background,
          result[0],
          "Expected background color"
        );
        browser.test.assertEq(
          foreground,
          result[1],
          "Expected foreground color"
        );
      }

      browser.test.notifyPass("insertCSS");
    } catch (e) {
      browser.test.fail(`Error: ${e} :: ${e.stack}`);
      browser.test.notifyFail("insertCSS");
    }
  }'''),
            files={
                'file2.css': '* { color: rgb(0, 113, 4) }',
            })

        extension.startup()

        extension.await_finish('insertCSS')

        extension.unload()

        self.browser.close_target(tab)

    def test_02_testInsertCSS_cleanup(self):
        tab = self.open_tab('http://mochi.test:8888/')

        extension = self.load_extension(
            manifest={
                'permissions': ['http://mochi.test/'],
            },
            background=JS('''async function background() {
    await browser.tabs.insertCSS({ code: "* { background: rgb(42, 42, 42) }" });
    await browser.tabs.insertCSS({ file: "customize_fg_color.css" });

    browser.test.notifyPass("insertCSS");
  }'''),
            files={
                'customize_fg_color.css': '* { color: rgb(255, 0, 0) }',
            })

        extension.startup()

        extension.await_finish('insertCSS')

        self.assertEqual(head_tab_pages.body_colours(tab), ['rgb(42, 42, 42)', 'rgb(255, 0, 0)'],
                         'The injected CSS code and file have been applied as expected')

        extension.unload()

        wait_for(lambda: head_tab_pages.body_colours(tab) == ['rgba(0, 0, 0, 0)', 'rgb(0, 0, 0)'],
                 what='the injected CSS code and file to be removed as expected')

        self.browser.close_target(tab)

    def test_03_csscode_cleanup_on_closed_windows(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['http://example.com/*'],
                'content_scripts': [
                    {
                        'matches': ['http://example.com/*'],
                        'css': ['content.css'],
                        'run_at': 'document_start',
                    },
                ],
            },
            files={
                'content.css': 'body { min-width: 15px; }',
            },
            background=JS('''async function() {
      browser.runtime.onConnect.addListener(port => {
        port.onDisconnect.addListener(() => {
          browser.test.sendMessage("port-disconnected");
        });
        browser.test.sendMessage("port-connected");
      });

      await browser.tabs.create({
        url: "http://example.com/",
        active: true,
      });

      await browser.tabs.insertCSS({
        code: "body { max-width: 50px; }",
      });

      // Create a port, as a way to detect when the content script has been
      // destroyed and any removeSheet error already collected (if it has been
      // raised during the content scripts cleanup).
      await browser.tabs.executeScript({
        code: `(${function () {
          const { maxWidth, minWidth } = window.getComputedStyle(document.body);
          browser.test.sendMessage("body-styles", { maxWidth, minWidth });
          browser.runtime.connect();
        }})();`,
      });
    }'''))

        extension.startup()

        # Waiting for content scripts to be injected
        styles = extension.await_message('body-styles')
        self.is_(styles['maxWidth'], '50px', 'tabs.insertCSS applied')
        self.is_(styles['minWidth'], '15px', 'manifest.content_scripts CSS applied')

        extension.await_message('port-connected')

        # Close tab and wait for content script port to be disconnected
        self.browser.close_target(self.browser.page('http://example.com/'))
        extension.await_message('port-disconnected')

        extension.unload()
