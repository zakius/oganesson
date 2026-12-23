"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_devtools_inspectedWindow.js.

Left out: the counts of the tab's target actors in
test_devtools_inspectedWindow_eval_target_lifecycle, objects of Gecko's
DevTools server. The task still checks that ten eval() calls at once all
answer.

Three checks fail on what Chromium does otherwise: a devtools page has
runtime.getBackgroundPage(), eval() of a value that can't be serialized gives
Chromium's details, and an exception's stack names no script of the add-on's.
An add-on's address starts with chrome-extension: here."""

import re

from extension_test_utils import JS, FirefoxTest
from firefox import head_devtools

TEST_TARGET_URL = 'http://mochi.test:8888/'


class DevToolsInspectedWindowTest(FirefoxTest):
    hosts = ('mochi.test',)
    routes = head_devtools.ROUTES

    def test_01_devtools_inspectedWindow_tabId(self):
        tab = self.open_tab(TEST_TARGET_URL)

        extension = self.load_extension(
            background=JS('''async function background() {
              browser.test.assertEq(
                undefined,
                browser.devtools,
                "No devtools APIs should be available in the background page"
              );

              const tabs = await browser.tabs.query({
                active: true,
                lastFocusedWindow: true,
              });
              browser.test.sendMessage("current-tab-id", tabs[0].id);
            }'''),
            manifest={'devtools_page': 'devtools_page.html'},
            files={
                'devtools_page.html': head_devtools.create_page(
                    'devtools_page.js', '<iframe src="/devtools_page_iframe.html"></iframe>'),
                'devtools_page.js': JS('''function devtools_page() {
                  browser.test.assertEq(
                    undefined,
                    browser.runtime.getBackgroundPage,
                    "The `runtime.getBackgroundPage` API method should be missing in a devtools_page context"
                  );

                  try {
                    let tabId = browser.devtools.inspectedWindow.tabId;
                    browser.test.sendMessage("inspectedWindow-tab-id", tabId);
                  } catch (err) {
                    browser.test.sendMessage("inspectedWindow-tab-id", undefined);
                    throw err;
                  }
                }'''),
                'devtools_page_iframe.html': head_devtools.create_page('devtools_page_iframe.js'),
                'devtools_page_iframe.js': JS('''function devtools_page_iframe() {
                  try {
                    let tabId = browser.devtools.inspectedWindow.tabId;
                    browser.test.sendMessage(
                      "devtools_page_iframe.inspectedWindow-tab-id",
                      tabId
                    );
                  } catch (err) {
                    browser.test.fail(`Error: ${err} :: ${err.stack}`);
                    browser.test.sendMessage(
                      "devtools_page_iframe.inspectedWindow-tab-id",
                      undefined
                    );
                  }
                }'''),
            })
        extension.startup()
        background_page_current_tab_id = extension.await_message('current-tab-id')

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)

        self.is_(extension.await_message('inspectedWindow-tab-id'),
                 background_page_current_tab_id,
                 'Got the expected tabId from devtool.inspectedWindow.tabId')
        self.is_(extension.await_message('devtools_page_iframe.inspectedWindow-tab-id'),
                 background_page_current_tab_id,
                 'Got the expected tabId from devtool.inspectedWindow.tabId called in a '
                 'devtool_page iframe')

        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)

    def test_02_devtools_inspectedWindow_eval(self):
        tab = self.open_tab(TEST_TARGET_URL)

        extension = self.load_extension(
            manifest={'devtools_page': 'devtools_page.html'},
            files={
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_page.js': JS('''function devtools_page() {
                  browser.test.onMessage.addListener(async (msg, ...args) => {
                    if (msg !== "inspectedWindow-eval-request") {
                      browser.test.fail(`Unexpected test message received: ${msg}`);
                      return;
                    }

                    try {
                      const [evalResult, errorResult] =
                        await browser.devtools.inspectedWindow.eval(...args);
                      browser.test.sendMessage("inspectedWindow-eval-result", {
                        evalResult,
                        errorResult,
                      });
                    } catch (err) {
                      browser.test.sendMessage("inspectedWindow-eval-result");
                      browser.test.fail(`Error: ${err} :: ${err.stack}`);
                    }
                  });
                  browser.test.sendMessage("devtools-page-loaded");
                }'''),
            })
        extension.startup()

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools-page-loaded')

        def evaluate(expression):
            extension.send_message('inspectedWindow-eval-request', expression)
            result = extension.await_message('inspectedWindow-eval-result')
            return result.get('evalResult'), result.get('errorResult')

        # Successful evaluation results.
        result, error = evaluate('window.location.href')
        self.is_(result, TEST_TARGET_URL, 'Got the expected eval result')
        self.is_(error, None, 'Got no exceptionInfo')

        # Error evaluation results.
        result, error = evaluate('window')
        self.is_(result, None, 'Got the expected eval result')
        self.is_(error, {
            'isError': True,
            'code': 'E_PROTOCOLERROR',
            'description': 'Inspector protocol error: %s',
            'details': ['TypeError: cyclic object value'],
        }, 'Got the expected exceptionInfo')

        # Exception evaluation results.
        result, error = evaluate("throw new Error('fake eval exception');")
        self.is_(result, None, 'Got the expected eval result')
        self.is_(error and error.get('isException'), True,
                 'Got the expected exceptionInfo.isException value')
        expected = r'Error: fake eval exception\n.*chrome-extension://'
        value = error and error.get('value')
        self.check(re.search(expected, str(value)),
                   f'Got exceptionInfo.value value {value} matches {expected}')

        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)

    def test_03_devtools_inspectedWindow_eval_in_page_and_panel(self):
        tab = self.open_tab(TEST_TARGET_URL)

        extension = self.load_extension(
            manifest={'devtools_page': 'devtools_page.html'},
            files={
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_page.js': JS('''async function devtools_page() {
                  await browser.devtools.panels.create(
                    "test-eval",
                    "fake-icon.png",
                    "devtools_panel.html"
                  );

                  browser.test.onMessage.addListener(async (msg, ...args) => {
                    switch (msg) {
                      case "inspectedWindow-page-eval-request": {
                        const [evalResult, errorResult] =
                          await browser.devtools.inspectedWindow.eval(...args);
                        browser.test.sendMessage("inspectedWindow-page-eval-result", {
                          evalResult,
                          errorResult,
                        });
                        break;
                      }
                      case "inspectedWindow-panel-eval-request":
                        // Ignore the test message expected by the devtools panel.
                        break;
                      default:
                        browser.test.fail(`Unexpected test message received: ${msg}`);
                    }
                  });

                  browser.test.sendMessage("devtools_panel_created");
                }'''),
                'devtools_panel.html': head_devtools.create_page(
                    'devtools_panel.js', 'DEVTOOLS PANEL'),
                'devtools_panel.js': JS('''function devtools_panel() {
                  browser.test.onMessage.addListener(async (msg, ...args) => {
                    switch (msg) {
                      case "inspectedWindow-panel-eval-request": {
                        const [evalResult, errorResult] =
                          await browser.devtools.inspectedWindow.eval(...args);
                        browser.test.sendMessage("inspectedWindow-panel-eval-result", {
                          evalResult,
                          errorResult,
                        });
                        break;
                      }
                      case "inspectedWindow-page-eval-request":
                        // Ignore the test message expected by the devtools page.
                        break;
                      default:
                        browser.test.fail(`Unexpected test message received: ${msg}`);
                    }
                  });
                  browser.test.sendMessage("devtools_panel_initialized");
                }'''),
            })
        extension.startup()

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools_panel_created')

        # Switch to the extension test panel.
        panel, = toolbox.extension_panels(extension)
        self.is_(toolbox.panel_title(panel), 'test-eval',
                 'Additional panel label is the expected label')
        toolbox.select(panel)
        extension.await_message('devtools_panel_initialized')

        for location in ('page', 'panel'):
            extension.send_message(f'inspectedWindow-{location}-eval-request',
                                   'window.location.href')
            result = extension.await_message(f'inspectedWindow-{location}-eval-result')
            self.is_(result.get('evalResult'), TEST_TARGET_URL,
                     f'Got the expected eval result in the {location}')

        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)

    def test_04_devtools_inspectedWindow_eval_target_lifecycle(self):
        tab = self.open_tab(TEST_TARGET_URL)

        extension = self.load_extension(
            manifest={'devtools_page': 'devtools_page.html'},
            files={
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_page.js': JS('''function devtools_page() {
                  browser.test.onMessage.addListener(async msg => {
                    if (msg !== "inspectedWindow-eval-requests") {
                      browser.test.fail(`Unexpected test message received: ${msg}`);
                      return;
                    }

                    const promises = [];
                    for (let i = 0; i < 10; i++) {
                      promises.push(browser.devtools.inspectedWindow.eval(`${i * 2}`));
                    }

                    await Promise.all(promises);
                    browser.test.sendMessage("inspectedWindow-eval-requests-done");
                  });
                  browser.test.sendMessage("devtools-page-loaded");
                }'''),
            })
        extension.startup()

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools-page-loaded')

        extension.send_message('inspectedWindow-eval-requests')
        extension.await_message('inspectedWindow-eval-requests-done')

        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)
