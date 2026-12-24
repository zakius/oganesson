"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_executeScript_bad.js.

The add-ons' code is Firefox's, as it is. forceGC() is Gecko's.

Left out: the webNavigation event of the other add-on's page in
testMatchDataURI, since this browser tells an add-on nothing of another add-on's
pages. The test waits for the page itself."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_tab_pages

NO_SETUP = '() => Promise.resolve()'

COMMAND = {
    'test-tabs-executeScript': {
        'suggested_key': {
            'default': 'Alt+Shift+K',
        },
    },
}


class TabsExecuteScriptBadTest(FirefoxTest):
    hosts = head_tab_pages.HOSTS
    routes = head_tab_pages.ROUTES

    def has_no_permission(self, manifest, content_setup=NO_SETUP, press_key=False):
        """testHasNoPermission()."""
        extension = self.load_extension(
            manifest=manifest,
            background=JS('''async function background(contentSetup) {
    browser.test.onMessage.addListener(async msg => {
      browser.test.assertEq(msg, "execute-script");

      await browser.test.assertRejects(
        browser.tabs.executeScript({
          file: "script.js",
        }),
        /Missing host permission for the tab/
      );

      browser.test.notifyPass("executeScript");
    });

    await contentSetup();

    browser.test.sendMessage("ready");
  }''', content_setup),
            files={
                'script.js': JS('''function () {
        browser.runtime.sendMessage("first script ran");
      }'''),
            })

        extension.startup()
        extension.await_message('ready')

        if press_key:
            head_tab_pages.press_command_key(self, extension)

        extension.send_message('execute-script')

        extension.await_finish('executeScript')
        extension.unload()

    def test_01_testBadPermissions(self):
        tab = self.open_tab('http://mochi.test:8888/')

        # Test no special permissions
        self.has_no_permission({'permissions': []})

        # Test tabs permissions
        self.has_no_permission({'permissions': ['tabs']})

        # Test no special permissions, commands, key press
        self.has_no_permission(
            {'permissions': [], 'commands': COMMAND},
            content_setup='''function () {
      browser.commands.onCommand.addListener(function (command) {
        if (command == "test-tabs-executeScript") {
          browser.test.sendMessage("tabs-command-key-pressed");
        }
      });
      return Promise.resolve();
    }''',
            press_key=True)

        # Test no special permissions, _execute_browser_action command
        self.has_no_permission(
            {
                'permissions': [],
                'browser_action': {},
                'commands': {
                    '_execute_browser_action': {
                        'suggested_key': {
                            'default': 'Alt+Shift+K',
                        },
                    },
                },
            },
            content_setup='''function () {
      browser.browserAction.onClicked.addListener(() => {
        browser.test.sendMessage("tabs-command-key-pressed");
      });
      return Promise.resolve();
    }''',
            press_key=True)

        # Test no special permissions, _execute_page_action command
        self.has_no_permission(
            {
                'permissions': [],
                'page_action': {},
                'commands': {
                    '_execute_page_action': {
                        'suggested_key': {
                            'default': 'Alt+Shift+K',
                        },
                    },
                },
            },
            content_setup='''async function () {
      browser.pageAction.onClicked.addListener(() => {
        browser.test.sendMessage("tabs-command-key-pressed");
      });
      let [tab] = await browser.tabs.query({
        active: true,
        currentWindow: true,
      });
      await browser.pageAction.show(tab.id);
    }''',
            press_key=True)

        # Test active tab, commands, no key press
        self.has_no_permission({'permissions': ['activeTab'], 'commands': COMMAND})

        # Test active tab, browser action, no click
        self.has_no_permission({'permissions': ['activeTab'], 'browser_action': {}})

        # Test active tab, page action, no click
        self.has_no_permission(
            {'permissions': ['activeTab'], 'page_action': {}},
            content_setup='''async function () {
      let [tab] = await browser.tabs.query({
        active: true,
        currentWindow: true,
      });
      await browser.pageAction.show(tab.id);
    }''')

        self.browser.close_target(tab)

    def test_02_testMatchDataURI(self):
        target = self.load_extension(
            files={
                'page.html': '''<!DOCTYPE html>
        <meta charset="utf-8">
        <iframe id="inherited" src="data:text/html;charset=utf-8,inherited"></iframe>
      ''',
            },
            background=JS('''function() {
      browser.tabs.create({
        active: true,
        url: browser.runtime.getURL("page.html"),
      });
    }'''))

        scripts = self.load_extension(
            manifest={
                'permissions': ['<all_urls>', 'webNavigation'],
            },
            background=JS('''function() {
      browser.webNavigation.onCompleted.addListener(({ url, frameId }) => {
        browser.test.log(`Document loading complete: ${url}`);
        if (frameId === 0) {
          browser.test.sendMessage("tab-ready", url);
        }
      });

      browser.test.onMessage.addListener(async msg => {
        if (msg !== "execute") {
          return;
        }
        await browser.test.assertRejects(
          browser.tabs.executeScript({
            code: "location.href;",
            allFrames: true,
          }),
          /Missing host permission/,
          "Should not execute in `data:` frame"
        );

        browser.test.sendMessage("done");
      });
    }'''))

        scripts.startup()
        target.startup()

        # Test extension page with a data: iframe.
        url = f'chrome-extension://{target.id}/page.html'
        page = self.browser.page(url)
        page.wait_loaded(url)
        page.close()

        scripts.send_message('execute')
        scripts.await_message('done')

        scripts.unload()
        # The add-on's tab closes with it.
        target.unload()

    def test_03_testBadURL(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['<all_urls>'],
            },
            background=JS('''async function background() {
    let promises = [
      new Promise(resolve => {
        browser.tabs.executeScript(
          {
            file: "http://example.com/script.js",
          },
          result => {
            browser.test.assertEq(undefined, result, "Result value");

            browser.test.assertTrue(
              browser.runtime.lastError instanceof Error,
              "runtime.lastError is Error"
            );

            browser.test.assertTrue(
              browser.runtime.lastError instanceof Error,
              "runtime.lastError is Error"
            );

            browser.test.assertEq(
              "Files to be injected must be within the extension",
              browser.runtime.lastError && browser.runtime.lastError.message,
              "runtime.lastError value"
            );

            browser.test.assertEq(
              "Files to be injected must be within the extension",
              browser.runtime.lastError && browser.runtime.lastError.message,
              "runtime.lastError value"
            );

            resolve();
          }
        );
      }),

      browser.tabs
        .executeScript({
          file: "http://example.com/script.js",
        })
        .catch(error => {
          browser.test.assertTrue(error instanceof Error, "Error is Error");

          browser.test.assertEq(
            null,
            browser.runtime.lastError,
            "runtime.lastError value"
          );

          browser.test.assertEq(
            null,
            browser.runtime.lastError,
            "runtime.lastError value"
          );

          browser.test.assertEq(
            "Files to be injected must be within the extension",
            error && error.message,
            "error value"
          );
        }),
    ];

    await Promise.all(promises);

    browser.test.notifyPass("executeScript-lastError");
  }'''))

        extension.startup()

        extension.await_finish('executeScript-lastError')

        extension.unload()
