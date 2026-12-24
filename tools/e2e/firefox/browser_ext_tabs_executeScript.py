"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_executeScript.js.

The add-on's code is Firefox's, except for these: a script without a result
gives null here, as Chromium's results are JSON, where Firefox gives undefined;
an error has no fileName, which only Gecko's errors have; and the frame ID that
no frame has is 123456789, as Number.MAX_SAFE_INTEGER isn't an integer to
Chromium's schemas. Left out: the counts of Firefox's message managers and of
MessageChannel's pending responses, which are Gecko's.
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head_tab_pages
from firefox.head import BASE


class TabsExecuteScriptTest(FirefoxTest):
    hosts = head_tab_pages.HOSTS
    routes = head_tab_pages.ROUTES

    def test_01_testExecuteScript(self):
        tab = self.open_tab(f'{BASE}file_iframe_document.html')

        extension = self.load_extension(
            manifest={
                'permissions': [
                    'http://mochi.test/',
                    'http://example.com/',
                    'webNavigation',
                ],
            },
            background=JS(r'''async function background() {
    try {
      // This promise is meant to be resolved when browser.tabs.executeScript({file: "script.js"})
      // is called and the content script does message back, registering the runtime.onMessage
      // listener here is meant to prevent intermittent failures due to a race on executing the
      // array of promises passed to the `await Promise.all(...)` below.
      const promiseRuntimeOnMessage = new Promise(resolve => {
        browser.runtime.onMessage.addListener(message => {
          browser.test.assertEq(
            "script ran",
            message,
            "Expected runtime message"
          );
          resolve();
        });
      });

      let [tab] = await browser.tabs.query({
        active: true,
        currentWindow: true,
      });
      let frames = await browser.webNavigation.getAllFrames({ tabId: tab.id });
      browser.test.assertEq(3, frames.length, "Expect exactly three frames");
      browser.test.assertEq(0, frames[0].frameId, "Main frame has frameId:0");
      browser.test.assertTrue(frames[1].frameId > 0, "Subframe has a valid id");

      browser.test.log(
        `FRAMES: ${frames[1].frameId} ${JSON.stringify(frames)}\n`
      );
      await Promise.all([
        browser.tabs
          .executeScript({
            code: "42",
          })
          .then(result => {
            browser.test.assertEq(
              1,
              result.length,
              "Expected one callback result"
            );
            browser.test.assertEq(42, result[0], "Expected callback result");
          }),

        browser.tabs
          .executeScript({
            file: "script.js",
            code: "42",
          })
          .then(
            () => {
              browser.test.fail(
                "Expected not to be able to execute a script with both file and code"
              );
            },
            error => {
              browser.test.assertTrue(
                /a 'code' or a 'file' property, but not both/.test(
                  error.message
                ),
                "Got expected error"
              );
            }
          ),

        browser.tabs
          .executeScript({
            file: "script.js",
          })
          .then(result => {
            browser.test.assertEq(
              1,
              result.length,
              "Expected one callback result"
            );
            browser.test.assertEq(
              null,
              result[0],
              "Expected callback result"
            );
          }),

        browser.tabs
          .executeScript({
            file: "script2.js",
          })
          .then(result => {
            browser.test.assertEq(
              1,
              result.length,
              "Expected one callback result"
            );
            browser.test.assertEq(27, result[0], "Expected callback result");
          }),

        browser.tabs
          .executeScript({
            code: "location.href;",
            allFrames: true,
          })
          .then(result => {
            browser.test.assertTrue(
              Array.isArray(result),
              "Result is an array"
            );

            browser.test.assertEq(
              2,
              result.length,
              "Result has correct length"
            );

            browser.test.assertTrue(
              /\/file_iframe_document\.html$/.test(result[0]),
              "First result is correct"
            );
            browser.test.assertEq(
              "http://mochi.test:8888/",
              result[1],
              "Second result is correct"
            );
          }),

        browser.tabs
          .executeScript({
            code: "location.href;",
            allFrames: true,
            matchAboutBlank: true,
          })
          .then(result => {
            browser.test.assertTrue(
              Array.isArray(result),
              "Result is an array"
            );

            browser.test.assertEq(
              3,
              result.length,
              "Result has correct length"
            );

            browser.test.assertTrue(
              /\/file_iframe_document\.html$/.test(result[0]),
              "First result is correct"
            );
            browser.test.assertEq(
              "http://mochi.test:8888/",
              result[1],
              "Second result is correct"
            );
            browser.test.assertEq(
              "about:blank",
              result[2],
              "Thirds result is correct"
            );
          }),

        browser.tabs
          .executeScript({
            code: "location.href;",
            runAt: "document_end",
          })
          .then(result => {
            browser.test.assertEq(1, result.length, "Expected callback result");
            browser.test.assertEq(
              "string",
              typeof result[0],
              "Result is a string"
            );

            browser.test.assertTrue(
              /\/file_iframe_document\.html$/.test(result[0]),
              "Result is correct"
            );
          }),

        browser.tabs
          .executeScript({
            code: "window",
          })
          .then(
            () => {
              browser.test.fail(
                "Expected error when returning non-structured-clonable object"
              );
            },
            error => {
              browser.test.assertEq(
                "Script '<anonymous code>' result is non-structured-clonable data",
                error.message,
                "Got expected error"
              );
            }
          ),

        browser.tabs
          .executeScript({
            code: "Promise.resolve(window)",
          })
          .then(
            () => {
              browser.test.fail(
                "Expected error when returning non-structured-clonable object"
              );
            },
            error => {
              browser.test.assertEq(
                "Script '<anonymous code>' result is non-structured-clonable data",
                error.message,
                "Got expected error"
              );
            }
          ),

        browser.tabs
          .executeScript({
            file: "script3.js",
          })
          .then(
            () => {
              browser.test.fail(
                "Expected error when returning non-structured-clonable object"
              );
            },
            error => {
              const expected =
                /Script '.*script3.js' result is non-structured-clonable data/;
              browser.test.assertTrue(
                expected.test(error.message),
                "Got expected error"
              );
            }
          ),

        browser.tabs
          .executeScript({
            frameId: 123456789,
            code: "42",
          })
          .then(
            () => {
              browser.test.fail(
                "Expected error when specifying invalid frame ID"
              );
            },
            error => {
              browser.test.assertEq(
                `Invalid frame IDs: [${123456789}].`,
                error.message,
                "Got expected error"
              );
            }
          ),

        browser.tabs
          .create({ url: "http://example.net/", active: false })
          .then(async tab => {
            await browser.tabs
              .executeScript(tab.id, {
                code: "42",
              })
              .then(
                () => {
                  browser.test.fail(
                    "Expected error when trying to execute on invalid domain"
                  );
                },
                error => {
                  browser.test.assertEq(
                    "Missing host permission for the tab",
                    error.message,
                    "Got expected error"
                  );
                }
              );

            await browser.tabs.remove(tab.id);
          }),

        browser.tabs
          .executeScript({
            code: "Promise.resolve(42)",
          })
          .then(result => {
            browser.test.assertEq(
              42,
              result[0],
              "Got expected promise resolution value as result"
            );
          }),

        browser.tabs
          .executeScript({
            code: "location.href;",
            runAt: "document_end",
            allFrames: true,
          })
          .then(result => {
            browser.test.assertTrue(
              Array.isArray(result),
              "Result is an array"
            );

            browser.test.assertEq(
              2,
              result.length,
              "Result has correct length"
            );

            browser.test.assertTrue(
              /\/file_iframe_document\.html$/.test(result[0]),
              "First result is correct"
            );
            browser.test.assertEq(
              "http://mochi.test:8888/",
              result[1],
              "Second result is correct"
            );
          }),

        browser.tabs
          .executeScript({
            code: "location.href;",
            frameId: frames[0].frameId,
          })
          .then(result => {
            browser.test.assertEq(1, result.length, "Expected one result");
            browser.test.assertTrue(
              /\/file_iframe_document\.html$/.test(result[0]),
              `Result for main frame (frameId:0) is correct: ${result[0]}`
            );
          }),

        browser.tabs
          .executeScript({
            code: "location.href;",
            frameId: frames[1].frameId,
          })
          .then(result => {
            browser.test.assertEq(1, result.length, "Expected one result");
            browser.test.assertEq(
              "http://mochi.test:8888/",
              result[0],
              "Result for frameId[1] is correct"
            );
          }),

        browser.tabs.create({ url: "http://example.com/" }).then(async tab => {
          let result = await browser.tabs.executeScript(tab.id, {
            code: "location.href",
          });

          browser.test.assertEq(
            "http://example.com/",
            result[0],
            "Script executed correctly in new tab"
          );

          await browser.tabs.remove(tab.id);
        }),

        promiseRuntimeOnMessage,
      ]);

      browser.test.notifyPass("executeScript");
    } catch (e) {
      browser.test.fail(`Error: ${e} :: ${e.stack}`);
      browser.test.notifyFail("executeScript");
    }
  }'''),
            files={
                'script.js': JS('''function () {
        browser.runtime.sendMessage("script ran");
      }'''),
                'script2.js': '27',
                'script3.js': 'window',
            })

        extension.startup()

        extension.await_finish('executeScript')

        extension.unload()

        self.browser.close_target(tab)
