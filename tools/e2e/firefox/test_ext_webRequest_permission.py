"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_permission.js.

The add-ons' code is Firefox's, as it is. Left out: the second half of
test_permissions, a page that Firefox's test prefs extensions.webapi.testing
make privileged. Chromium's counterpart is the Chrome Web Store's hosts, which
no test server can stand for."""

from extension_test_utils import JS, FirefoxTest

BASE_URL = 'http://example.com'
HTML = {'Content-Type': 'text/html'}
SCRIPT = {'Content-Type': 'text/javascript'}


def page(name):
    return (200, HTML, f'''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
</head>
<body>

<script src="http://example.org/data/file_WebRequest_permission_original.js"></script>
<script>
"use strict";

window.parent.postMessage({{
  page: "{name}",
  script: window.testScript,
}}, "*");
</script>
</body>
</html>
'''.encode())


def script(name):
    return 200, SCRIPT, f'"use strict";\nwindow.testScript = "{name}";\n'.encode()


class WebRequestPermissionTest(FirefoxTest):
    hosts = ('example.com', 'example.org')
    routes = {
        '/dummy': (200, HTML, b'<!DOCTYPE html><html></html>'),
        '/data/file_WebRequest_permission_original.html': page('original'),
        '/data/file_WebRequest_permission_redirected.html': page('redirected'),
        '/data/file_WebRequest_permission_original.js': script('original'),
        '/data/file_WebRequest_permission_redirected.js': script('redirected'),
    }

    def test_01_permissions(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['webRequest', 'webRequestBlocking', '<all_urls>'],
            },
            background=JS(r'''function background() {
    browser.webRequest.onBeforeRequest.addListener(
      details => {
        if (details.url.includes("_original")) {
          let redirectUrl = details.url
            .replace("example.org", "example.com")
            .replace("_original", "_redirected");
          return { redirectUrl };
        }
        return {};
      },
      { urls: ["<all_urls>"] },
      ["blocking"]
    );
  }'''))
        extension.startup()

        content_page = self.open_tab(f'{BASE_URL}/dummy')
        results = content_page.eval(r'''(async () => {
            let iframe = document.createElement("iframe");
            document.body.appendChild(iframe);
            let promise = new Promise(resolve => {
              addEventListener("message", event => resolve(event.data), {once: true});
            });
            iframe.setAttribute(
              "src",
              "http://example.com/data/file_WebRequest_permission_original.html"
            );
            return await promise;
        })()''')
        self.is_(results['page'], 'redirected',
                 'Regular webRequest redirect works on an unprivileged page')
        self.is_(results['script'], 'redirected',
                 'Regular webRequest redirect works from an unprivileged page')

        extension.unload()
        self.browser.close_target(content_page)

    def test_02_missing_required_perm_for_blocking_error(self):
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', '<all_urls>']},
            background=JS(r'''function background() {
    const expectedError =
      "Using webRequest.addListener with the blocking option " +
      "requires the 'webRequestBlocking' permission.";
    const expectedErrorOnAuthRequired =
      "Using webRequest.onAuthRequired.addListener with the blocking option " +
      "requires either the 'webRequestBlocking' or 'webRequestAuthProvider' permission.";

    const blockingEvents = [
      "onBeforeRequest",
      "onBeforeSendHeaders",
      "onHeadersReceived",
      "onAuthRequired",
    ];

    for (let eventName of blockingEvents) {
      browser.test.assertThrows(
        () => {
          browser.webRequest[eventName].addListener(
            () => {},
            { urls: ["<all_urls>"] },
            ["blocking"]
          );
        },
        eventName === "onAuthRequired"
          ? expectedErrorOnAuthRequired
          : expectedError,
        `Got the expected exception for a blocking webRequest.${eventName} listener`
      );
    }
  }'''))
        extension.startup()
        extension.unload()
