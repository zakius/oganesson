"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_permission_xhr.js.

The pages and the content scripts are Firefox's, as they are."""

import json

from extension_test_utils import FirefoxTest
from firefox.head_contentscript import html

RUN_TESTS = r'''  async function runTests(cx) {
    function xhr(XMLHttpRequest) {
      return url => {
        return new Promise((resolve, reject) => {
          let req = new XMLHttpRequest();
          req.open("GET", url);
          req.addEventListener("load", resolve);
          req.addEventListener("error", reject);
          req.send();
        });
      };
    }

    function run(shouldFail, fetch) {
      function passListener() {
        browser.test.succeed(`${cx}.${fetch.name} pass listener`);
      }

      function failListener() {
        browser.test.fail(`${cx}.${fetch.name} fail listener`);
      }

      /* eslint-disable no-else-return */
      if (shouldFail) {
        return fetch("http://example.org/example.txt").then(
          failListener,
          passListener
        );
      } else {
        return fetch("http://example.com/example.txt").then(
          passListener,
          failListener
        );
      }
      /* eslint-enable no-else-return */
    }

    try {
      await run(true, xhr(XMLHttpRequest));
      await run(false, xhr(XMLHttpRequest));
      await run(true, xhr(window.XMLHttpRequest));
      await run(false, xhr(window.XMLHttpRequest));
      await run(true, fetch);
      await run(false, fetch);
      await run(true, window.fetch);
      await run(false, window.fetch);
    } catch (err) {
      browser.test.fail(`Error: ${err} :: ${err.stack}`);
      browser.test.notifyFail("permission_xhr");
    }
  }'''

BACKGROUND = '''  async function background(runTestsFn) {
    await runTestsFn("bg");
    browser.test.notifyPass("permission_xhr");
  }'''

PERMISSION_PAGE = '''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
</head>
<body>

<script>
"use strict";

/* globals privilegedFetch, privilegedXHR */
/* eslint-disable mozilla/balanced-listeners */

addEventListener("message", function rcv() {
  removeEventListener("message", rcv, false);

  function assertTrue(condition, description) {
    postMessage({msg: "assertTrue", condition, description}, "*");
  }

  function assertThrows(func, expectedError, msg) {
    try {
      func();
    } catch (e) {
      assertTrue(expectedError.test(e), msg + ": threw " + e);
      return;
    }

    assertTrue(false, "Function did not throw, " +
                      "expected error should have matched " + expectedError);
  }

  function passListener() {
    assertTrue(true, "Content XHR has no elevated privileges");
    postMessage({"msg": "finish"}, "*");
  }

  function failListener() {
    assertTrue(false, "Content XHR has no elevated privileges");
    postMessage({"msg": "finish"}, "*");
  }

  assertThrows(function() { new privilegedXHR(); },
               /Permission denied to access object/,
               "Content should not be allowed to construct a privileged XHR constructor");

  assertThrows(function() { new privilegedFetch(); },
               / is not a constructor/,
               "Content should not be allowed to construct a privileged fetch() constructor");

  let req = new XMLHttpRequest();
  req.addEventListener("load", failListener);
  req.addEventListener("error", passListener);
  req.open("GET", "http://example.org/example.txt");
  req.send();
}, false);
</script>

</body>
</html>
'''

PAGE_XHR_PAGE = r'''<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
</head>
<body>

<script>
"use strict";

addEventListener("message", async function() {
  const url = new URL("/return_headers.sjs", location).href;

  const webpageFetchResult = await fetch(url).then(res => res.json());
  const webpageXhrResult = await new Promise(resolve => {
    const req = new XMLHttpRequest();
    req.open("GET", url);
    req.addEventListener("load", () => resolve(JSON.parse(req.responseText)),
                         {once: true});
    req.addEventListener("error", () => resolve({error: "webpage xhr failed to complete"}),
                         {once: true});
    req.send();
  });

  postMessage({
    type: "testPageGlobals",
    webpageFetchResult,
    webpageXhrResult,
  }, "*");
}, {once: true});
</script>

</body>
</html>
'''

CONTENT_SCRIPT = '''  async function contentScript() {
    const content = this.content;

    const { webpageFetchResult, webpageXhrResult } = await new Promise(
      resolve => {
        const listenPageMessage = event => {
          if (!event.data || event.data.type !== "testPageGlobals") {
            return;
          }

          window.removeEventListener("message", listenPageMessage);

          browser.test.assertEq(
            true,
            !!content.XMLHttpRequest,
            "The content script should have access to content.XMLHTTPRequest"
          );
          browser.test.assertEq(
            true,
            !!content.fetch,
            "The content script should have access to window.pageFetch"
          );

          resolve(event.data);
        };

        window.addEventListener("message", listenPageMessage);

        window.postMessage({}, "*");
      }
    );

    const url = new URL("/return_headers.sjs", location).href;

    await Promise.all([
      new Promise((resolve, reject) => {
        const req = new content.XMLHttpRequest();
        req.open("GET", url);
        req.addEventListener("load", () =>
          resolve(JSON.parse(req.responseText))
        );
        req.addEventListener("error", reject);
        req.send();
      }),
      content.fetch(url).then(res => res.json()),
    ])
      .then(async ([xhrResult, fetchResult]) => {
        browser.test.assertEq(
          webpageFetchResult.referer,
          fetchResult.referer,
          "window.pageFetch referrer is the same of a webpage fetch request"
        );
        browser.test.assertEq(
          webpageFetchResult.origin,
          fetchResult.origin,
          "window.pageFetch origin is the same of a webpage fetch request"
        );

        browser.test.assertEq(
          webpageXhrResult.referer,
          xhrResult.referer,
          "content.XMLHttpRequest referrer is the same of a webpage fetch request"
        );
      })
      .catch(error => {
        browser.test.fail(`Unexpected error: ${error}`);
      });

    browser.test.notifyPass("content-script-page-xhr");
  }'''


def return_headers(request_headers):
    """Firefox's return_headers.sjs."""
    headers = {name.lower(): value for name, value in request_headers.items()}
    return 200, {'Content-Type': 'text/plain'}, json.dumps(headers).encode()


class PermissionXhrTest(FirefoxTest):
    hosts = ('xpcshell.test', 'example.com', 'example.org')
    routes = {
        '/example.txt': (200, {}, b'ok'),
        '/return_headers.sjs': return_headers,
        '/data/file_permission_xhr.html': html(PERMISSION_PAGE),
        '/data/file_page_xhr.html': html(PAGE_XHR_PAGE),
    }

    def test_01_simple(self):
        extension = self.load_extension(
            background=f'({BACKGROUND})({RUN_TESTS})',
            manifest={
                'permissions': ['http://example.com/'],
                'content_scripts': [{
                    'matches': ['http://xpcshell.test/data/file_permission_xhr.html'],
                    'js': ['content.js'],
                }],
            },
            files={'content.js': '(async runTestsFn => {' + r'''
        await runTestsFn("content");

        window.wrappedJSObject.privilegedFetch = fetch;
        window.wrappedJSObject.privilegedXHR = XMLHttpRequest;

        window.addEventListener("message", function rcv({ data }) {
          switch (data.msg) {
            case "test":
              break;

            case "assertTrue":
              browser.test.assertTrue(data.condition, data.description);
              break;

            case "finish":
              window.removeEventListener("message", rcv);
              browser.test.sendMessage("content-script-finished");
              break;
          }
        });
        window.postMessage("test", "*");
''' + f'}})({RUN_TESTS})'})
        extension.startup()
        page = self.open_tab('http://xpcshell.test/data/file_permission_xhr.html')
        extension.await_message('content-script-finished')
        self.browser.close_target(page)
        extension.await_finish('permission_xhr')
        extension.unload()

    def test_page_xhr(self):
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': ['http://xpcshell.test/*'], 'js': ['content.js']}]},
            files={'content.js': f'({CONTENT_SCRIPT})()'})
        extension.startup()
        page = self.open_tab('http://xpcshell.test/data/file_page_xhr.html')
        extension.await_finish('content-script-page-xhr')
        self.browser.close_target(page)
        extension.unload()
