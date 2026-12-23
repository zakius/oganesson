"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_dnr_across_redirects.js.

The add-on's code is Firefox's, as it is. createHttpServer() is the class's
server (head_dnr.py).
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head_dnr


def outcome(headers):
    # Return the method as seen by the server, so that the test can confirm that
    # the method as seen by the server matches the method as seen by DNR.
    return 200, {'outcome': 'server-' + headers['Method']}, b''


class DnrAcrossRedirectsTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/redirect_from_303': (303, {'Location': '/redirect_to?303'}, b''),
        '/redirect_from_307': (307, {'Location': '/redirect_to?307'}, b''),
        '/redirect_to': outcome,
    }

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        head_dnr.serve_every_method(cls.server)

    def test_01_match_across_redirects(self):
        extension = self.load_extension(
            manifest={
                'host_permissions': ['<all_urls>'],
                'permissions': ['declarativeNetRequestWithHostAccess'],
            },
            background=JS('''async function background() {
      await browser.declarativeNetRequest.updateSessionRules({
        addRules: [
          {
            id: 1,
            condition: {
              requestMethods: ["get", "post"],
              urlFilter: "/redirect_from",
            },
            action: {
              type: "modifyHeaders",
              responseHeaders: [
                // Because the request is redirected, the fetch() caller should
                // not observe this header:
                { operation: "append", header: "outcome", value: "pre_redir" },
              ],
            },
          },
          {
            id: 2,
            // HTTP 302 and 303 should convert redirects to GET:
            condition: {
              requestMethods: ["get"],
              urlFilter: "/redirect_to",
            },
            action: {
              type: "modifyHeaders",
              responseHeaders: [
                { operation: "append", header: "outcome", value: "match_get" },
              ],
            },
          },
          {
            // HTTP 307 should preserve HTTP method.
            id: 3,
            condition: {
              requestMethods: ["post"],
              urlFilter: "/redirect_to",
            },
            action: {
              type: "modifyHeaders",
              responseHeaders: [
                { operation: "append", header: "outcome", value: "match_post" },
              ],
            },
          },
        ],
      });

      async function getOutcome(method, path) {
        const url = `http://example.com${path}`;
        const { headers } = await fetch(url, { method });
        return headers.get("outcome");
      }

      // Regression test for bug 1909081:
      browser.test.assertEq(
        "server-GET, match_get",
        await getOutcome("POST", "/redirect_from_303"),
        "HTTP 303 changes POST to GET, and DNR should match GET"
      );

      browser.test.assertEq(
        "server-POST, match_post",
        await getOutcome("POST", "/redirect_from_307"),
        "HTTP 307 keeps POST as POST, and DNR should match POST"
      );

      browser.test.sendMessage("done");
    }'''))
        extension.startup()
        extension.await_message('done')
        extension.unload()
