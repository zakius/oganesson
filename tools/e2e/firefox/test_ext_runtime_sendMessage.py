"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_runtime_sendMessage.js.

The add-ons' code is Firefox's. Cu.forceGC() is DevTools'
HeapProfiler.collectGarbage in the background page, whose process has the
page in its frame too. browser.test.onMessage of a page in a frame of the
background page, which the harness doesn't reach, is called from there.

Left out: the fileName, lineNumber and stack of the error for an answer that
went out of scope, which are Gecko's properties of an Error."""

import json

from extension_test_utils import JS, FirefoxTest
from firefox.head_mochitest import HTML, PAGES

REPLY_BACKGROUND = JS(r'''function background() {
  browser.runtime.onMessage.addListener((msg, sender, respond) => {
    if (msg == "respond-now") {
      respond(msg);
    } else if (msg == "respond-soon") {
      setTimeout(() => {
        respond(msg);
      }, 0);
      return true;
    } else if (msg == "respond-promise") {
      return Promise.resolve(msg);
    } else if (msg == "respond-promise-false") {
      return Promise.resolve(false);
    } else if (msg == "respond-false") {
      // return false means that respond() is not expected to be called.
      setTimeout(() => respond("should be ignored"));
      return false;
    } else if (msg == "respond-never") {
      return undefined;
    } else if (msg == "respond-error") {
      return Promise.reject(new Error(msg));
    } else if (msg == "throw-error") {
      throw new Error(msg);
    } else if (msg === "respond-uncloneable") {
      return Promise.resolve(window);
    } else if (msg === "reject-uncloneable") {
      return Promise.reject(window);
    } else if (msg == "reject-undefined") {
      return Promise.reject();
    } else if (msg == "throw-undefined") {
      throw undefined; // eslint-disable-line no-throw-literal
    }
  });

  browser.runtime.onMessage.addListener((msg, sender, respond) => {
    if (msg == "respond-now") {
      respond("hello");
    } else if (msg == "respond-now-2") {
      respond(msg);
    }
  });

  browser.runtime.onMessage.addListener(msg => {
    if (msg == "respond-now") {
      // If a response from another listener is received first, this
      // exception should be ignored.  Test fails if it is not.

      // All this is of course stupid, but some extensions depend on it.
      msg.blah.this.throws();
    }
  });

  let childFrame = document.createElement("iframe");
  childFrame.src = "extensionpage.html";
  document.body.appendChild(childFrame);
}''')

REPLY_SENDER = JS(r'''function senderScript() {
  Promise.all([
    browser.runtime.sendMessage("respond-now"),
    browser.runtime.sendMessage("respond-now-2"),
    new Promise(resolve =>
      browser.runtime.sendMessage("respond-soon", resolve)
    ),
    browser.runtime.sendMessage("respond-promise"),
    browser.runtime.sendMessage("respond-promise-false"),
    browser.runtime.sendMessage("respond-false"),
    browser.runtime.sendMessage("respond-never"),
    new Promise(resolve => {
      browser.runtime.sendMessage("respond-never", response => {
        resolve(response);
      });
    }),

    browser.runtime
      .sendMessage("respond-error")
      .catch(error => Promise.resolve({ error })),
    browser.runtime
      .sendMessage("throw-error")
      .catch(error => Promise.resolve({ error })),

    browser.runtime
      .sendMessage("respond-uncloneable")
      .catch(error => Promise.resolve({ error })),
    browser.runtime
      .sendMessage("reject-uncloneable")
      .catch(error => Promise.resolve({ error })),
    browser.runtime
      .sendMessage("reject-undefined")
      .catch(error => Promise.resolve({ error })),
    browser.runtime
      .sendMessage("throw-undefined")
      .catch(error => Promise.resolve({ error })),
  ])
    .then(
      ([
        respondNow,
        respondNow2,
        respondSoon,
        respondPromise,
        respondPromiseFalse,
        respondFalse,
        respondNever,
        respondNever2,
        respondError,
        throwError,
        respondUncloneable,
        rejectUncloneable,
        rejectUndefined,
        throwUndefined,
      ]) => {
        browser.test.assertEq(
          "respond-now",
          respondNow,
          "Got the expected immediate response"
        );
        browser.test.assertEq(
          "respond-now-2",
          respondNow2,
          "Got the expected immediate response from the second listener"
        );
        browser.test.assertEq(
          "respond-soon",
          respondSoon,
          "Got the expected delayed response"
        );
        browser.test.assertEq(
          "respond-promise",
          respondPromise,
          "Got the expected promise response"
        );
        browser.test.assertEq(
          false,
          respondPromiseFalse,
          "Got the expected false value as a promise result"
        );
        browser.test.assertEq(
          undefined,
          respondFalse,
          "Got the expected no-response when onMessage returns false"
        );
        browser.test.assertEq(
          undefined,
          respondNever,
          "Got the expected no-response resolution"
        );
        browser.test.assertEq(
          undefined,
          respondNever2,
          "Got the expected no-response resolution"
        );

        browser.test.assertEq(
          "respond-error",
          respondError.error.message,
          "Got the expected error response"
        );
        browser.test.assertEq(
          "throw-error",
          throwError.error.message,
          "Got the expected thrown error response"
        );

        browser.test.assertEq(
          "Could not establish connection. Receiving end does not exist.",
          respondUncloneable.error.message,
          "An uncloneable response should be ignored"
        );
        browser.test.assertEq(
          "An unexpected error occurred",
          rejectUncloneable.error.message,
          "Got the expected error for a rejection with an uncloneable value"
        );
        browser.test.assertEq(
          "An unexpected error occurred",
          rejectUndefined.error.message,
          "Got the expected error for a void rejection"
        );
        browser.test.assertEq(
          "An unexpected error occurred",
          throwUndefined.error.message,
          "Got the expected error for a void throw"
        );

        browser.test.notifyPass("sendMessage");
      }
    )
    .catch(e => {
      browser.test.fail(`Error: ${e} :: ${e.stack}`);
      browser.test.notifyFail("sendMessage");
    });
}''')

BLOB_BACKGROUND = JS(r'''function background() {
  browser.runtime.onMessage.addListener(msg => {
    // eslint-disable-next-line mozilla/use-isInstance -- this function runs in an extension
    browser.test.assertTrue(msg.blob instanceof Blob, "Message is a blob");
    return Promise.resolve(msg);
  });

  let childFrame = document.createElement("iframe");
  childFrame.src = "extensionpage.html";
  document.body.appendChild(childFrame);
}''')

BLOB_SENDER = JS(r'''function senderScript() {
  browser.runtime
    .sendMessage({ blob: new Blob(["hello"]) })
    .then(response => {
      browser.test.assertTrue(
        // eslint-disable-next-line mozilla/use-isInstance -- this function runs in an extension
        response.blob instanceof Blob,
        "Response is a blob"
      );
      browser.test.notifyPass("sendBlob");
    });
}''')

GC_BACKGROUND = JS(r'''function background() {
  let savedResolve, savedRespond;

  browser.runtime.onMessage.addListener((msg, _, respond) => {
    browser.test.log(`Got request: ${msg}`);
    switch (msg) {
      case "ping":
        respond("pong");
        return;

      case "promise-save":
        return new Promise(resolve => {
          savedResolve = resolve;
        });
      case "promise-resolve":
        savedResolve("saved-resolve");
        return;
      case "promise-never":
        return new Promise(() => {});

      case "callback-save":
        savedRespond = respond;
        return true;
      case "callback-call":
        savedRespond("saved-respond");
        return;
      case "callback-never":
        return true;
    }
  });

  const frame = document.createElement("iframe");
  frame.src = "page.html";
  document.body.appendChild(frame);
}''')

GC_PAGE = JS(r'''function page() {
  browser.test.onMessage.addListener(msg => {
    browser.runtime.sendMessage(msg).then(
      response => {
        if (response) {
          browser.test.log(`Got response: ${response}`);
          browser.test.sendMessage(response);
        }
      },
      error => {
        browser.test.assertEq(
          "Promised response from onMessage listener went out of scope",
          error.message,
          `Promise rejected with the correct error message`
        );
        browser.test.sendMessage("rejected");
      }
    );
  });
  browser.test.sendMessage("ready");
}''')

CONTEXTS_BACKGROUND = JS(r'''function background() {
  browser.runtime.onMessage.addListener((msg, _, respond) => {
    browser.test.log(`Background got request: ${msg}`);

    switch (msg) {
      case "ask-bg-fast":
        respond("bg-respond");
        return true;

      case "ask-bg-slow":
        return new Promise(r => setTimeout(() => r("bg-promise")), 1000);
    }
  });
  browser.test.sendMessage("bg-ready");
}''')

CONTEXTS_PAGE = JS(r'''function () {
  browser.runtime.onMessage.addListener((msg, _, respond) => {
    browser.test.log(`Page got request: ${msg}`);

    switch (msg) {
      case "ask-page-fast":
        respond("page-respond");
        return true;

      case "ask-page-slow":
        return new Promise(r => setTimeout(() => r("page-promise")), 500);
    }
  });
  browser.test.sendMessage("page-ready");
}''')

CONTEXTS_CONTENT_SCRIPT = JS(r'''function () {
  Promise.all([
    browser.runtime.sendMessage("ask-bg-fast"),
    browser.runtime.sendMessage("ask-bg-slow"),
    browser.runtime.sendMessage("ask-page-fast"),
    browser.runtime.sendMessage("ask-page-slow"),
  ]).then(responses => {
    browser.test.assertEq(
      responses.join(),
      ["bg-respond", "bg-promise", "page-respond", "page-promise"].join(),
      "Got all expected responses from correct contexts"
    );
    browser.test.notifyPass("cs-done");
  });
}''')

SENDER_PAGE = '<!DOCTYPE html><meta charset="utf-8"><script src="senderScript.js"></script>'
PAGE = '<!DOCTYPE html><meta charset=utf-8><script src=page.js></script>'


class RuntimeSendMessageTest(FirefoxTest):
    routes = {'/data/file_sample.html': (200, HTML, PAGES['file_sample.html'].encode())}

    def test_01_runtimeSendMessageReply(self):
        extension = self.load_extension(
            background=REPLY_BACKGROUND,
            files={
                'senderScript.js': REPLY_SENDER,
                'extensionpage.html': SENDER_PAGE,
            })

        extension.startup()
        extension.await_finish('sendMessage')
        extension.unload()

    def test_02_runtimeSendMessageBlob(self):
        extension = self.load_extension(
            background=BLOB_BACKGROUND,
            files={
                'senderScript.js': BLOB_SENDER,
                'extensionpage.html': SENDER_PAGE,
            })

        extension.startup()
        extension.await_finish('sendBlob')
        extension.unload()

    def test_03_sendMessageResponseGC(self):
        extension = self.load_extension(
            background=GC_BACKGROUND,
            files={
                'page.html': PAGE,
                'page.js': GC_PAGE,
            })

        extension.startup()
        extension.await_message('ready')
        background = self.browser.extension_background(extension.id)
        self.addCleanup(background.close)

        def send_message(message):
            background.eval(f'void frames[0].__fxtestDeliver([{json.dumps(message)}])')

        # Setup long-running tasks before GC.
        send_message('promise-save')
        send_message('callback-save')

        # Test returning a Promise that can never resolve.
        send_message('promise-never')

        send_message('ping')
        extension.await_message('pong')

        background.call('HeapProfiler.collectGarbage')
        extension.await_message('rejected')

        # Test returning `true` without holding the response handle.
        send_message('callback-never')

        send_message('ping')
        extension.await_message('pong')

        background.call('HeapProfiler.collectGarbage')
        extension.await_message('rejected')

        # Test that promises from long-running tasks didn't get GCd.
        send_message('promise-resolve')
        extension.await_message('saved-resolve')

        send_message('callback-call')
        extension.await_message('saved-respond')

        extension.unload()

    def test_04_sendMessage_async_response_multiple_contexts(self):
        extension = self.load_extension(
            background=CONTEXTS_BACKGROUND,
            manifest={
                'content_scripts': [{
                    'matches': ['http://localhost/*/file_sample.html'],
                    'js': ['cs.js'],
                }],
            },
            files={
                'page.html': PAGE,
                'page.js': CONTEXTS_PAGE,
                'cs.js': CONTEXTS_CONTENT_SCRIPT,
            })

        extension.startup()
        extension.await_message('bg-ready')

        page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        extension.await_message('page-ready')

        content = self.open_tab(self.server.url('/data/file_sample.html', 'localhost'))
        extension.await_finish('cs-done')
        self.browser.close_target(content)

        self.browser.close_target(page)
        extension.unload()
