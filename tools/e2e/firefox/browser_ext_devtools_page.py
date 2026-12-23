"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_devtools_page.js.

In Chromium a content script's messages and ports reach the add-on's devtools
page too, as they reach its other pages: the first task's two checks of
Firefox's bug 1383310 fail."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_devtools


class DevToolsPageTest(FirefoxTest):
    hosts = ('mochi.test',)
    routes = head_devtools.ROUTES

    def test_01_devtools_page_runtime_api_messaging(self):
        tab = self.open_tab('http://mochi.test:8888/')

        extension = self.load_extension(
            background=JS('''function background() {
              browser.runtime.onMessage.addListener((msg, sender) => {
                if (sender.tab) {
                  browser.test.sendMessage("content_script_message_received");
                }
              });

              browser.runtime.onConnect.addListener(port => {
                if (port.sender.tab) {
                  browser.test.sendMessage("content_script_port_received");
                  return;
                }

                let portMessageReceived = false;

                port.onDisconnect.addListener(() => {
                  browser.test.assertTrue(
                    portMessageReceived,
                    "Got a port message before the port disconnect event"
                  );
                  browser.test.sendMessage("devtools_page_connect.done");
                });

                port.onMessage.addListener(msg => {
                  portMessageReceived = true;
                  browser.test.assertEq(
                    "devtools -> background port message",
                    msg,
                    "Got the expected message from the devtools page"
                  );
                  port.postMessage("background -> devtools port message");
                });
              });
            }'''),
            manifest={
                'devtools_page': 'devtools_page.html',
                'content_scripts': [
                    {
                        'js': ['content_script.js'],
                        'matches': ['http://mochi.test/*'],
                    },
                ],
            },
            files={
                'content_script.js': JS('''function content_script() {
                  browser.test.onMessage.addListener(msg => {
                    switch (msg) {
                      case "content_script.send_message":
                        browser.runtime.sendMessage("content_script_message");
                        break;
                      case "content_script.connect_port": {
                        const port = browser.runtime.connect();
                        port.disconnect();
                        break;
                      }
                      default:
                        browser.test.fail(
                          `Unexpected message ${msg} received by content script`
                        );
                    }
                  });

                  browser.test.sendMessage("content_script_loaded");
                }'''),
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_page.js': JS('''function devtools_page() {
                  browser.runtime.onConnect.addListener(port => {
                    // Fail if a content script port has been received by the devtools page (Bug 1383310).
                    if (port.sender.tab) {
                      browser.test.fail(
                        `A DevTools page should not receive ports from content scripts`
                      );
                    }
                  });

                  browser.runtime.onMessage.addListener((msg, sender) => {
                    // Fail if a content script message has been received by the devtools page (Bug 1383310).
                    if (sender.tab) {
                      browser.test.fail(
                        `A DevTools page should not receive messages from content scripts`
                      );
                    }
                  });

                  const port = browser.runtime.connect();
                  port.onMessage.addListener(msg => {
                    browser.test.assertEq(
                      "background -> devtools port message",
                      msg,
                      "Got the expected message from the background page"
                    );
                    port.disconnect();
                  });
                  port.postMessage("devtools -> background port message");

                  browser.test.sendMessage("devtools_page_loaded");
                }'''),
            })

        extension.startup()
        # Firefox runs the content scripts of an add-on that starts in the
        # pages that are open already. So does this browser.
        extension.await_message('content_script_loaded')

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools_page_loaded')

        # The connection 'devtools_page -> background'.
        extension.await_message('devtools_page_connect.done')

        # Send a message from the content script and expect it to be received from
        # the background page (repeated twice to be sure that the devtools_page had
        # the chance to receive the message and fail as expected).
        for _ in range(2):
            extension.send_message('content_script.send_message')
            extension.await_message('content_script_message_received')

        # Create a port from the content script and expect a port to be received from
        # the background page (repeated twice to be sure that the devtools_page had
        # the chance to receive the message and fail as expected).
        for _ in range(2):
            extension.send_message('content_script.connect_port')
            extension.await_message('content_script_port_received')

        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)

    def test_02_devtools_page_and_extension_tab_messaging(self):
        tab = self.open_tab('http://mochi.test:8888/')

        extension = self.load_extension(
            background=JS('''function background() {
              browser.runtime.onMessage.addListener((msg, sender) => {
                if (sender.tab) {
                  browser.test.sendMessage("extension_tab_message_received");
                }
              });

              browser.runtime.onConnect.addListener(port => {
                if (port.sender.tab) {
                  browser.test.sendMessage("extension_tab_port_received");
                }
              });

              browser.tabs.create({ url: browser.runtime.getURL("extension_tab.html") });
            }'''),
            manifest={'devtools_page': 'devtools_page.html'},
            files={
                'extension_tab.html': head_devtools.create_page(
                    'extension_tab.js', '<h1>Extension Tab Page</h1>'),
                'extension_tab.js': JS('''function extension_tab() {
                  browser.test.onMessage.addListener(msg => {
                    switch (msg) {
                      case "extension_tab.send_message":
                        browser.runtime.sendMessage("content_script_message");
                        break;
                      case "extension_tab.connect_port": {
                        const port = browser.runtime.connect();
                        port.disconnect();
                        break;
                      }
                      default:
                        browser.test.fail(
                          `Unexpected message ${msg} received by content script`
                        );
                    }
                  });

                  browser.test.sendMessage("extension_tab_loaded");
                }'''),
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_page.js': JS('''function devtools_page() {
                  browser.runtime.onConnect.addListener(() => {
                    browser.test.sendMessage("devtools_page_onconnect");
                  });

                  browser.runtime.onMessage.addListener(() => {
                    browser.test.sendMessage("devtools_page_onmessage");
                  });

                  browser.test.sendMessage("devtools_page_loaded");
                }'''),
            })

        extension.startup()
        extension.await_message('extension_tab_loaded')

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools_page_loaded')

        extension.send_message('extension_tab.send_message')
        # The devtools page and the background page both get the message.
        extension.await_message('devtools_page_onmessage')
        extension.await_message('extension_tab_message_received')

        extension.send_message('extension_tab.connect_port')
        # And both get the port.
        extension.await_message('devtools_page_onconnect')
        extension.await_message('extension_tab_port_received')

        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)
