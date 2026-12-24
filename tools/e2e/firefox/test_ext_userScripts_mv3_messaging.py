"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_userScripts_mv3_messaging.js.

The add-ons' code is Firefox's, but a user script has no wrappedJSObject here,
and a content script no cloneInto() or exportFunction()
(webextensions/README.md in dubna): the user script posts a message to the
page, which a content script passes on. The user turns on "Allow User Scripts"
first (head_userScripts.py). A restart is one of the browser, and no event page
runs after it until the user script's message starts one.

Left out:

- The texts of the errors of runtime.sendMessage() and connect(), which are
  Chromium's, and the errors for an extension ID, options and a message that
  can't be cloned, which Chromium takes or refuses in its own way.
- What the user script's ReferenceError says when messaging is off.
"""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import DUMMY
from firefox.head_userScripts import grant_user_scripts, keep_for_restart, restart


class UserScriptsMv3MessagingTest(FirefoxTest):
    hosts = ('example.com', 'example.net')
    routes = {'/dummy': DUMMY}

    def start(self, extension_id, background, files, manifest=None):
        grant_user_scripts(self, extension_id)
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': extension_id}},
                'manifest_version': 3,
                'optional_permissions': ['userScripts'],
                'host_permissions': ['*://example.com/*'],
                **(manifest or {}),
            },
            background=background, files=files)
        extension.startup()
        extension.await_message('registered')
        return extension

    def check_page(self, extension, *messages):
        """A page with the user script, until the add-on sent `messages`."""
        page = self.open_tab('http://example.com/dummy')
        for message in messages:
            extension.await_message(message)
        self.browser.close_target(page)

    def check_event_page_stopped(self, extension):
        """testAssertions.assertBackgroundStatusStopped()."""
        prefix = f'chrome-extension://{extension.id}/'
        self.check(not any(target['url'].startswith(prefix) for target in self.browser.targets()),
                   "the add-on's event page is stopped")

    def test_01_runtime_messaging_errors(self):
        extension = self.start(
            '@test_runtime_messaging_errors',
            JS(r'''async function background() {
      await browser.userScripts.configureWorld({ messaging: true });
      await browser.userScripts.register([
        {
          id: "error checker",
          matches: ["*://example.com/dummy"],
          js: [{ file: "userscript.js" }],
        },
      ]);
      browser.test.sendMessage("registered");
    }'''),
            files={
                'contentscript_expose_test.js': JS(r'''() => {
        // userscript.js does not have browser.test: it posts its calls here.
        window.addEventListener("message", ({ data }) => {
          browser.test[data.name]?.(...data.args);
        });
      }'''),
                'userscript.js': JS(r'''async () => {
        const contentscriptTest = {};
        for (const name of ["assertTrue", "assertEq", "fail", "sendMessage"]) {
          contentscriptTest[name] = (...args) =>
            window.postMessage({ name, args }, "*");
        }
        function assertThrows(cb, desc) {
          let thrown = false;
          try {
            cb();
          } catch (e) {
            thrown = true;
          }
          contentscriptTest.assertTrue(thrown, desc);
        }
        async function assertRejects(promise, expectedError, desc) {
          let actualErrorMessage;
          try {
            await promise;
            actualErrorMessage = "Unexpectedly not rejected";
          } catch (e) {
            actualErrorMessage = e.message;
          }
          contentscriptTest.assertEq(expectedError, actualErrorMessage, desc);
        }

        try {
          // runtime.sendMessage tests:
          assertThrows(
            () => browser.runtime.sendMessage(),
            "sendMessage without params"
          );
          await assertRejects(
            browser.runtime.sendMessage("msg"),
            "Could not establish connection. Receiving end does not exist.",
            "Expected error when there is no onUserScriptMessage handler"
          );

          // runtime.connect tests:
          assertThrows(
            () => browser.runtime.connect({ unknownProp: true }),
            "connect with unrecognized property"
          );
          assertThrows(
            () => browser.runtime.connect({}, {}),
            "connect with too many parameters"
          );
        } catch (e) {
          contentscriptTest.fail(`Unexpected error in userscript.js: ${e}`);
        }
        contentscriptTest.sendMessage("done");
      }'''),
            },
            manifest={
                'content_scripts': [{
                    'js': ['contentscript_expose_test.js'],
                    'matches': ['*://example.com/dummy'],
                    'run_at': 'document_start',
                }],
            })

        self.check_page(extension, 'done')

        extension.unload()

    def test_02_onUserScriptMessage(self):
        extension = self.start(
            '@test_onUserScriptMessage',
            JS(r'''function background() {
      // Set up message listeners. The user script will send multiple messages,
      // and ultimately send a message will all responses received so far.
      // NOTE: To make sure that the functionality is independent of other
      // messaging APIs, we only register runtime.onUserScriptMessage here,
      // and no other extension messaging APIs.
      browser.runtime.onUserScriptMessage.addListener(
        (msg, sender, sendResponse) => {
          // worldId defaults to "" when not specified in userScripts.register
          // and userScripts.configureWorld. That default value should appear
          // here as sender.userScriptWorldId (also an empty string).
          browser.test.assertEq(
            "",
            sender.userScriptWorldId,
            `Expected userScriptWorldId in onUserScriptMessage for: ${msg}`
          );
          switch (msg) {
            case "expectPromiseResult":
              return Promise.resolve("Promise");
            case "expectSendResponse":
              sendResponse("sendResponse");
              return;
            case "expectSendResponseAsync":
              // eslint-disable-next-line mozilla/no-arbitrary-setTimeout
              setTimeout(() => sendResponse("sendResponseAsync"), 50);
              return true;
            case "expectDefaultResponse":
              return;
            default:
              browser.test.assertDeepEq(
                ["Promise", "sendResponse", "sendResponseAsync", null],
                msg.map(response => response ?? null),
                "All sendMessage calls got the expected response"
              );
              browser.test.sendMessage("testRuntimeSendMessage:done");
          }
        }
      );
      browser.runtime.onInstalled.addListener(async () => {
        await browser.userScripts.configureWorld({ messaging: true });
        await browser.userScripts.register([
          {
            id: "messaging checker",
            matches: ["*://example.com/dummy"],
            js: [{ file: "userscript.js" }],
          },
        ]);
        browser.test.sendMessage("registered");
      });
    }'''),
            files={'userscript.js': JS(r'''async () => {
        // browser.runtime.sendMessage should be available because we call
        // userScripts.configureWorld({ messaging: true }) before page load.
        let responses = [
          await browser.runtime.sendMessage("expectPromiseResult"),
          await browser.runtime.sendMessage("expectSendResponse"),
          await browser.runtime.sendMessage("expectSendResponseAsync"),
          await browser.runtime.sendMessage("expectDefaultResponse"),
        ];
        browser.runtime.sendMessage(responses);
      }''')})

        # Loading page that should trigger runtime.sendMessage
        self.check_page(extension, 'testRuntimeSendMessage:done')

        keep_for_restart(self, extension)
        restart(self, extension)
        self.check_event_page_stopped(extension)

        # The page's runtime.sendMessage from a user script wakes the event page
        # to fire runtime.onUserScriptMessage.
        self.check_page(extension, 'testRuntimeSendMessage:done')

        extension.unload()

    def test_03_configureWorld_messaging_existing_world(self):
        extension = self.start(
            '@test_configureWorld_messaging_existing_world',
            JS(r'''async function background() {
      let msgCount = 0;
      browser.runtime.onUserScriptMessage.addListener(async (msg, sender) => {
        ++msgCount;
        browser.test.assertEq(
          "non_default_worldId",
          sender.userScriptWorldId,
          "Expected userScriptWorldId in onUserScriptMessage"
        );
        if (msgCount === 1) {
          browser.test.assertEq("initial_message", msg, "Initial message");
          browser.test.log("Calling configureWorld with messaging=false");
          await browser.userScripts.configureWorld({
            worldId: "non_default_worldId",
            messaging: false,
          });
          return;
        }
        if (msgCount === 2) {
          browser.test.assertEq("after_messaging_false", msg, "Second message");
          return;
        }
        // After reload.
        browser.test.fail(`Unexpected onUserScriptMessage ${msgCount}: ${msg}`);
      });
      browser.runtime.onMessage.addListener((msg, sender) => {
        browser.test.assertFalse(
          "userScriptWorldId" in sender,
          "No userScriptWorldId in runtime.onMessage"
        );
        browser.test.assertEq(
          2,
          msgCount,
          "Should reach reportResultViaContentScript after reloading page"
        );
        browser.test.assertTrue(
          ["Result:ReferenceError", "Result:TypeError"].includes(msg),
          "Expected (error) message after reload when messaging=false"
        );
        browser.test.sendMessage("done");
      });
      browser.runtime.onMessageExternal.addListener(msg => {
        browser.test.fail(`Unexpected message: ${msg}`);
      });
      await browser.userScripts.configureWorld({ messaging: true });
      await browser.userScripts.register([
        {
          id: "Test effect of configureWorld(messaging=false) and reload",
          matches: ["*://example.com/dummy"],
          js: [{ file: "userscript.js" }],
          worldId: "non_default_worldId",
        },
      ]);
      browser.test.sendMessage("registered");
    }'''),
            files={
                'contentscript_result_reporter.js': JS(r'''() => {
        window.addEventListener("message", ({ data }) => {
          browser.runtime.sendMessage(data);
        });
      }'''),
                'userscript.js': JS(r'''async () => {
        try {
          await browser.runtime.sendMessage("initial_message");
          await browser.runtime.sendMessage("after_messaging_false");
          // ^ we expect runtime.sendMessage() to succeed despite configuring
          // messaging to false, because we only check the flag when the APIs
          // are initialized in the sandbox. This is consistent with Chrome's
          // behavior. Note that the specification permits this behavior (but
          // it also allows the implementation to fail if desired):
          // https://github.com/w3c/webextensions/blob/d16807376b/proposals/multiple_user_script_worlds.md#L191-L193

          location.reload();
          // ^ after reloading the page, we expect the messaging=false flag to
          // be enforced, and the first runtime.sendMessage() call should fail
          // and fall through to the catch below.
        } catch (e) {
          window.postMessage(`Result:${e.name}`, "*");
        }
      }'''),
            },
            manifest={
                'content_scripts': [{
                    'js': ['contentscript_result_reporter.js'],
                    'matches': ['*://example.com/dummy'],
                    'run_at': 'document_start',
                }],
            })

        self.check_page(extension, 'done')

        extension.unload()

    def test_04_onUserScriptConnect(self):
        extension = self.start(
            '@test_onUserScriptConnect',
            JS(r'''function background() {
      browser.runtime.onUserScriptConnect.addListener(port => {
        browser.test.assertEq(
          "connect_world",
          port.sender.userScriptWorldId,
          `Expected userScriptWorldId in onUserScriptConnect: ${port.name}`
        );
        if (port.name === "first_port") {
          port.onMessage.addListener(msg => {
            browser.test.assertDeepEq(
              { messageBack: { hi: 1 } },
              msg,
              "port.onMessage triggered from user script"
            );
            port.disconnect();
            // ^ should trigger port.onDisconnect in the user script, which
            // will signal back the status by connecting again to second_port.
          });
          port.onDisconnect.addListener(() => {
            // We should not expect a disconnect, because we call
            // port.disconnect() from this end.
            browser.test.fail(`Unexpected port.onDisconnect: ${port.error}`);
          });
          port.postMessage({ hi: 1 });
          return;
        }
        if (port.name === "second_port") {
          port.onMessage.addListener(msg => {
            browser.test.assertDeepEq(
              { errorFromFirstPort: null },
              msg,
              "When we disconnect first_port, other port.error should be null"
            );
            browser.test.sendMessage("port.onMessage:done");
          });
          port.onDisconnect.addListener(() => {
            browser.test.assertDeepEq(
              null,
              port.error ?? null,
              "Our port.error when other side (user script) disconnects"
            );
            browser.test.sendMessage("port.onDisconnect:done");
          });
          return;
        }
        browser.test.fail(`Unexpected port: ${port.name}`);
      });
      browser.runtime.onInstalled.addListener(async () => {
        await browser.userScripts.configureWorld({ messaging: true });
        await browser.userScripts.register([
          {
            id: "messaging checker",
            matches: ["*://example.com/dummy"],
            js: [{ file: "userscript.js" }],
            worldId: "connect_world",
          },
        ]);
        browser.test.sendMessage("registered");
      });
    }'''),
            files={'userscript.js': JS(r'''() => {
        let port = browser.runtime.connect({ name: "first_port" });
        port.onMessage.addListener(msg => {
          port.postMessage({ messageBack: msg });
        });
        port.onDisconnect.addListener(() => {
          let port2 = browser.runtime.connect({ name: "second_port" });
          port2.postMessage({ errorFromFirstPort: port.error ?? null });
          port2.disconnect();
        });
      }''')})

        # Loading page that should trigger runtime.connect
        self.check_page(extension, 'port.onMessage:done', 'port.onDisconnect:done')

        keep_for_restart(self, extension)
        restart(self, extension)
        self.check_event_page_stopped(extension)

        # The page's runtime.connect from a user script wakes the event page to
        # fire runtime.onUserScriptConnect.
        self.check_page(extension, 'port.onMessage:done', 'port.onDisconnect:done')

        extension.unload()

    def test_05_onUserScriptConnect_port_disconnect_on_navigate(self):
        extension = self.start(
            '@test_onUserScriptConnect_port_disconnect_on_navigate',
            JS(r'''async function background() {
        browser.runtime.onUserScriptConnect.addListener(port => {
          browser.test.assertEq("", port.name, "Got default port.name");
          browser.test.assertEq(
            "",
            port.sender.userScriptWorldId,
            "Got default userScriptWorldId"
          );
          port.onDisconnect.addListener(() => {
            browser.test.assertDeepEq(
              null,
              port.error ?? null,
              "Closing port due to a navigation is not an error"
            );
            browser.test.sendMessage("done");
          });
          port.postMessage("bye");
        });
        await browser.userScripts.configureWorld({ messaging: true });
        await browser.userScripts.register([
          {
            id: "messaging checker",
            matches: ["*://example.com/dummy"],
            js: [{ file: "userscript.js" }],
          },
        ]);
        browser.test.sendMessage("registered");
      }'''),
            files={'userscript.js': JS(r'''() => {
          let port = browser.runtime.connect();

          // Prevent bfcache from keeping doc + port alive.
          // eslint-disable-next-line mozilla/balanced-listeners
          window.addEventListener("unload", () => {});

          // Global var to avoid garbage collection:
          globalThis.portReference = port;

          port.onMessage.addListener(msg => {
            // Change URL. Note: not matched by matches[] above.
            location.search = "?something_else";
            // ^ Note: we expect the context to unload. If the test times out
            // after this point, it may be due to the page unexpectedly not
            // being unloaded, e.g. due to it being stored in the bfcache.
            // We disable the bfcache with the unload listener above.
          });
        }''')})

        self.check_page(extension, 'done')

        extension.unload()
