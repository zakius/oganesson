"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_devtools_inspectedWindow_reload.js.

The pages of file_inspectedwindow_reload_target.sjs are routes of their own
here, as the harness's server gives a route no query: `?test=injected-script&
frames=3` is `injected-script-3`. https://example.com/ is plain HTTP.

Left out: that a page of another origin gets a new browsing context, and
browsingContext.customUserAgent once DevTools is closed. Both are Gecko's; the
user agent that pages see then is checked. The cross-origin iframe is a target
of its own in DevTools where Firefox compares remote types."""

import json

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_devtools
from harness import Page, wait_for

SJS = f'{head.DIR}file_inspectedwindow_reload_target.sjs/'
TEST_BASE = f'http://mochi.test:8888{SJS}'

IFRAME_HTML = b'''
  <!doctype html>
  <html>
    <head>
      <meta charset=utf8>
      <script>
        globalThis.initialUserAgent = navigator.userAgent;
      </script>
    </head>
    <body>
      <h1>Iframe</h1>
    </body>
  </html>'''


def handle_cache_test_request(headers):
    if headers.get('Pragma') and headers.get('Cache-Control'):
        text = f'{headers["Pragma"]}:{headers["Cache-Control"]}'
    else:
        text = 'empty cache headers'
    return 200, {'Content-Type': 'text/plain; charset=UTF-8'}, text.encode()


def handle_user_agent_test_request(headers):
    user_agent = headers.get('User-Agent')
    # We always want the iframe to have a different host from the top-level document.
    iframe_host = 'example.org' if headers.get('Host') == 'example.com' else 'example.com'
    return 200, {'Content-Type': 'text/html'}, f'''
  <!doctype html>
  <html>
    <head>
      <meta charset=utf8>
      <title>test</title>
      <script>
        "use strict";
        /*
         * Store the user agent very early in the document loading process
         * so we can assert in tests that it is set early enough.
         */
        globalThis.initialUserAgent = navigator.userAgent;
        globalThis.userAgentHeader = {json.dumps(user_agent)};
      </script>
    </head>
    <body>
      <h1>Top-level</h1>
      <h2>{user_agent or 'no user-agent header'}</h2>
      <iframe src='http://{iframe_host}{SJS}user-agent-iframe'></iframe>
    </body>
  </html>'''.encode()


def injected_script_page(frames):
    """handleInjectedScriptTestRequest(), with `frames` nested iframes."""
    content = f'<iframe seamless src="injected-script-{frames - 1}"></iframe>' if frames else ''
    return 200, {'Content-Type': 'text/html; charset=UTF-8'}, f'''<!DOCTYPE html>
    <html>
      <head>
       <meta charset="utf-8">
       <style>
         iframe {{ width: 100%; height: {frames * 150}px; }}
       </style>
      </head>
      <body>
       <h1>IFRAME {frames}</h1>
       <pre>injected script NOT executed</pre>
       <script type="text/javascript">
         window.pageScriptExecutedFirst = true;
       </script>
       {content}
      </body>
    </html>
  '''.encode()


class DevToolsInspectedWindowReloadTest(FirefoxTest):
    hosts = ('mochi.test', 'example.com', 'example.org')
    routes = {
        f'{SJS}cache': handle_cache_test_request,
        f'{SJS}user-agent': handle_user_agent_test_request,
        f'{SJS}user-agent-iframe': (200, head_devtools.HTML, IFRAME_HTML),
        **{f'{SJS}injected-script-{frames}': injected_script_page(frames) for frames in range(4)},
    }

    def start_reload_test_case(self, page, background, devtools_page):
        """runReloadTestCase(), up to its testCase()."""
        tab = self.open_tab(TEST_BASE + page)
        extension = self.load_extension(
            background=background,
            manifest={
                'devtools_page': 'devtools_page.html',
                'permissions': ['webNavigation', '<all_urls>'],
            },
            files={
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_page.js': devtools_page,
            })
        extension.startup()

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        # Wait the test extension to be ready.
        extension.await_message('devtools_inspected_window_reload.ready')
        return tab, extension, toolbox

    def end_reload_test_case(self, tab, extension, toolbox):
        toolbox.close()
        self.browser.close_target(tab)
        extension.unload()

    def test_01_devtools_inspectedWindow_reload_ignore_cache(self):
        tab, extension, toolbox = self.start_reload_test_case(
            'cache',
            background=JS('''function background() {
              // Wait until the devtools page is ready to run the test.
              browser.runtime.onMessage.addListener(async msg => {
                if (msg !== "devtools_page.ready") {
                  browser.test.fail(`Unexpected message received: ${msg}`);
                  return;
                }

                const tabs = await browser.tabs.query({ active: true });
                const activeTabId = tabs[0].id;
                let reloads = 0;

                browser.webNavigation.onCompleted.addListener(async details => {
                  if (details.tabId == activeTabId && details.frameId == 0) {
                    reloads++;

                    // This test expects two `devtools.inspectedWindow.reload` calls:
                    // the first one without any options and the second one with
                    // `ignoreCache=true`.
                    let expectedContent;
                    let enabled;

                    switch (reloads) {
                      case 1:
                        enabled = false;
                        expectedContent = "empty cache headers";
                        break;
                      case 2:
                        enabled = true;
                        expectedContent = "no-cache:no-cache";
                        break;
                    }

                    if (!expectedContent) {
                      browser.test.fail(`Unexpected number of tab reloads: ${reloads}`);
                    } else {
                      try {
                        const code = `document.body.textContent`;
                        const [text] = await browser.tabs.executeScript(activeTabId, {
                          code,
                        });

                        browser.test.assertEq(
                          text,
                          expectedContent,
                          `Got the expected cache headers with ignoreCache=${enabled}`
                        );
                      } catch (err) {
                        browser.test.fail(`Error: ${err.message} - ${err.stack}`);
                      }
                    }

                    browser.test.sendMessage(
                      "devtools_inspectedWindow_reload_checkIgnoreCache.done"
                    );
                  }
                });

                browser.test.sendMessage("devtools_inspected_window_reload.ready");
              });
            }'''),
            devtools_page=JS('''async function devtoolsPage() {
              browser.test.onMessage.addListener(msg => {
                switch (msg) {
                  case "no-ignore-cache":
                    browser.devtools.inspectedWindow.reload();
                    break;
                  case "ignore-cache":
                    browser.devtools.inspectedWindow.reload({ ignoreCache: true });
                    break;
                  default:
                    browser.test.fail(`Unexpected test message received: ${msg}`);
                }
              });

              browser.runtime.sendMessage("devtools_page.ready");
            }'''))

        for test_message in ('no-ignore-cache', 'ignore-cache'):
            extension.send_message(test_message)
            extension.await_message('devtools_inspectedWindow_reload_checkIgnoreCache.done')

        self.end_reload_test_case(tab, extension, toolbox)

    def check_user_agent(self, tab, expected):
        """checkUserAgent(): of the tab's page, and of the iframe in it."""
        frame = Page(wait_for(
            lambda: next((t for t in self.browser.targets() if t['type'] == 'iframe'
                          and t['url'].endswith('/user-agent-iframe')), None),
            what='the cross origin sub frame'))
        try:
            for name, page in (('the page', tab), ('the iframe', frame)):
                wait_for(lambda page=page: page.eval('!!globalThis.initialUserAgent'),
                         what=f'{name} to load')
                self.is_(page.eval('navigator.userAgent'), expected,
                         f'expected navigator.userAgent value in {name}')
                self.is_(page.eval('initialUserAgent'), expected,
                         f'expected navigator.userAgent value at startup in {name}')
            self.is_(tab.eval('userAgentHeader'), expected, 'user agent header has expected value')
        finally:
            frame.close()

    def test_02_devtools_inspectedWindow_reload_custom_user_agent(self):
        custom_user_agent = 'CustomizedUserAgent'
        tab, extension, toolbox = self.start_reload_test_case(
            'user-agent',
            background=JS('''function background() {
              browser.runtime.onMessage.addListener(async msg => {
                if (msg !== "devtools_page.ready") {
                  browser.test.fail(`Unexpected message received: ${msg}`);
                  return;
                }

                browser.test.sendMessage("devtools_inspected_window_reload.ready");
              });
            }'''),
            devtools_page=JS('''function devtoolsPage() {
              browser.test.onMessage.addListener(async msg => {
                switch (msg) {
                  case "no-custom-user-agent":
                    await browser.devtools.inspectedWindow.reload({});
                    break;
                  case "custom-user-agent":
                    await browser.devtools.inspectedWindow.reload({
                      userAgent: "CustomizedUserAgent",
                    });
                    break;
                  default:
                    browser.test.fail(`Unexpected test message received: ${msg}`);
                }
              });

              browser.runtime.sendMessage("devtools_page.ready");
            }'''))

        initial_user_agent = tab.eval('navigator.userAgent')

        # Check that calling inspectedWindow.reload without userAgent does not change the user
        # agent of the page.
        head_devtools.wait_reload(tab, lambda: extension.send_message('no-custom-user-agent'))
        self.check_user_agent(tab, initial_user_agent)

        # Check that calling inspectedWindow.reload with userAgent does change the user agent of
        # the page.
        head_devtools.wait_reload(tab, lambda: extension.send_message('custom-user-agent'))
        self.check_user_agent(tab, custom_user_agent)

        # Check that the user agent persists after a reload.
        head_devtools.wait_reload(tab, lambda: tab.call('Page.reload'))
        self.check_user_agent(tab, custom_user_agent)

        # Check that the user agent persists after navigating to a different origin.
        head_devtools.navigate_to_with_devtools_open(
            self, toolbox, tab, f'http://example.com{SJS}user-agent')
        self.check_user_agent(tab, custom_user_agent)

        # Check that closing DevTools resets the user agent of the page to its initial value.
        toolbox.close()
        self.is_(tab.eval('navigator.userAgent'), initial_user_agent,
                 'expected navigator.userAgent value')
        head_devtools.wait_reload(tab, lambda: tab.call('Page.reload'))
        self.check_user_agent(tab, initial_user_agent)

        self.browser.close_target(tab)
        extension.unload()

    def test_03_devtools_inspectedWindow_reload_injected_script(self):
        tab, extension, toolbox = self.start_reload_test_case(
            'injected-script-3',
            background=JS('''function background() {
              function getIframesTextContent() {
                let docs = [];
                for (
                  let iframe, doc = document;
                  doc;
                  doc = iframe && iframe.contentDocument
                ) {
                  docs.push(doc);
                  iframe = doc.querySelector("iframe");
                }

                return docs.map(doc => doc.querySelector("pre").textContent);
              }

              browser.runtime.onMessage.addListener(async msg => {
                if (msg !== "devtools_page.ready") {
                  browser.test.fail(`Unexpected message received: ${msg}`);
                  return;
                }

                const tabs = await browser.tabs.query({ active: true });
                const activeTabId = tabs[0].id;
                let reloads = 0;

                browser.webNavigation.onCompleted.addListener(async details => {
                  if (details.tabId == activeTabId && details.frameId == 0) {
                    reloads++;

                    let expectedContent;
                    let enabled;

                    switch (reloads) {
                      case 1:
                        enabled = false;
                        expectedContent = "injected script NOT executed";
                        break;
                      case 2:
                        enabled = true;
                        expectedContent = "injected script executed first";
                        break;
                      default:
                        browser.test.fail(`Unexpected number of tab reloads: ${reloads}`);
                    }

                    if (!expectedContent) {
                      browser.test.fail(`Unexpected number of tab reloads: ${reloads}`);
                    } else {
                      let expectedResults = new Array(4).fill(expectedContent);
                      let code = `(${getIframesTextContent})()`;

                      try {
                        let [results] = await browser.tabs.executeScript(activeTabId, {
                          code,
                        });

                        browser.test.assertEq(
                          JSON.stringify(expectedResults),
                          JSON.stringify(results),
                          `Got the expected result with injectScript=${enabled}`
                        );
                      } catch (err) {
                        browser.test.fail(`Error: ${err.message} - ${err.stack}`);
                      }
                    }

                    browser.test.sendMessage(
                      `devtools_inspectedWindow_reload_injectedScript.done`
                    );
                  }
                });

                browser.test.sendMessage("devtools_inspected_window_reload.ready");
              });
            }'''),
            devtools_page=JS('''function devtoolsPage() {
              function injectedScript() {
                if (!window.pageScriptExecutedFirst) {
                  window.addEventListener(
                    "DOMContentLoaded",
                    function listener() {
                      document.querySelector("pre").textContent =
                        "injected script executed first";
                    },
                    { once: true }
                  );
                }
              }

              browser.test.onMessage.addListener(msg => {
                switch (msg) {
                  case "no-injected-script":
                    browser.devtools.inspectedWindow.reload({});
                    break;
                  case "injected-script":
                    browser.devtools.inspectedWindow.reload({
                      injectedScript: `new ${injectedScript}`,
                    });
                    break;
                  default:
                    browser.test.fail(`Unexpected test message received: ${msg}`);
                }
              });

              browser.runtime.sendMessage("devtools_page.ready");
            }'''))

        for test_message in ('no-injected-script', 'injected-script'):
            extension.send_message(test_message)
            extension.await_message('devtools_inspectedWindow_reload_injectedScript.done')

        self.end_reload_test_case(tab, extension, toolbox)
