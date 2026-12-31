"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_xhr_cors.js.

The content script's code is Firefox's, but for HTMLDocument.isInstance(), which
only Gecko has. Differences:
- A Manifest V2 content script's requests to hosts without permission can use
  CORS here, as a Manifest V3 one's in both browsers. Firefox's can't (its bug
  1605197), so those checks run in Manifest V3 only, and so does the Origin of a
  same-origin POST, which Firefox leaves out in Manifest V2.
- A data: URL that the page's policy blocks loads in Manifest V3 too. Firefox's
  test expects that once its bug 1766813 is fixed."""

from extension_test_utils import JS, FirefoxTest

CONTENT_SCRIPT = JS('''async function contentScript(manifest_version) {
    function runXHR(url, extraXHRProps, method = "GET") {
      return new Promise(resolve => {
        let x = new XMLHttpRequest();
        x.open(method, url);
        Object.assign(x, extraXHRProps);
        x.onloadend = () => resolve(x);
        x.send();
      });
    }
    async function checkXHR({
      description,
      url,
      extraXHRProps,
      method,
      expected,
    }) {
      let { status, response } = expected;
      let x = await runXHR(url, extraXHRProps, method);
      browser.test.assertEq(status, x.status, `${description} - status`);
      browser.test.assertEq(response, x.response, `${description} - body`);
    }

    await checkXHR({
      description: "Same-origin",
      url: "http://example.com/nocors",
      expected: { status: 200, response: "no cors" },
    });

    await checkXHR({
      description: "Cross-origin without CORS",
      url: "http://example.org/nocors",
      expected: { status: 0, response: "" },
    });

    if (manifest_version === 3) {
      await checkXHR({
        description: "Cross-origin with CORS",
        url: "http://example.org/cors-enabled",
        expected: { status: 200, response: "cors_response" },
      });
    }

    // MV2 allowed cross-origin requests in content scripts with host
    // permissions, but MV3 does not.
    await checkXHR({
      description: "Cross-origin without CORS, with permission",
      url: "http://example.net/nocors",
      expected:
        manifest_version === 2
          ? { status: 200, response: "no cors" }
          : { status: 0, response: "" },
    });

    await checkXHR({
      description: "Cross-origin with CORS (and permission)",
      url: "http://example.net/cors-enabled",
      expected: { status: 200, response: "cors_response" },
    });

    await checkXHR({
      description: "data:-URL while page blocks data: via CSP",
      url: "data:,data-url",
      expected: { status: 200, response: "data-url" },
    });

    {
      let x = await runXHR("http://example.com/dummy.json", {
        responseType: "json",
      });
      browser.test.assertTrue(x.response instanceof Object, "is JSON object");
      browser.test.assertEq(x.response.mykey, "kvalue", "can read parsed JSON");
    }

    {
      let x = await runXHR("http://example.com/dummy", {
        responseType: "document",
      });
      browser.test.assertTrue(x.response instanceof HTMLDocument, "is doc");
      browser.test.assertTrue(
        x.response.querySelector("#id_of_some_element"),
        "got parsed document"
      );
    }

    await checkXHR({
      description: "Same-origin Origin header",
      url: "http://example.com/return-origin",
      expected: { status: 200, response: "undefined" },
    });

    if (manifest_version === 3) {
      await checkXHR({
        description: "Same-origin POST Origin header",
        url: "http://example.com/return-origin",
        method: "POST",
        expected: { status: 200, response: "http://example.com" },
      });
    }

    if (manifest_version === 3) {
      await checkXHR({
        description: "Cross-origin (CORS) Origin header",
        url: "http://example.org/return-origin",
        expected: { status: 200, response: "http://example.com" },
      });
    }

    if (manifest_version === 3) {
      await checkXHR({
        description: "Cross-origin (CORS) POST Origin header",
        url: "http://example.org/return-origin",
        method: "POST",
        expected: { status: 200, response: "http://example.com" },
      });
    }

    browser.test.sendMessage("done");
  }''')

DUMMY = b'''<script id="id_of_some_element" nonce="kindasecret">
      // Clobber XMLHttpRequest API to allow us to verify that the page's value
      // for it does not affect the XMLHttpRequest API in the content script.
      window.XMLHttpRequest = "This is not XMLHttpRequest";
      </script>
    '''


class XhrCorsTest(FirefoxTest):
    hosts = ('example.com', 'example.net', 'example.org')
    routes = {
        '/dummy': (200, {
            'Content-Type': 'text/html; charset=utf-8',
            # A very strict CSP.
            'Content-Security-Policy':
                "default-src; script-src 'nonce-kindasecret'; connect-src http:",
        }, DUMMY),
        '/dummy.json': (200, {}, b'{"mykey": "kvalue"}'),
        '/nocors': (200, {}, b'no cors'),
        '/cors-enabled': (200, {'Access-Control-Allow-Origin': 'http://example.com'},
                          b'cors_response'),
        '/return-origin': lambda headers: (200, {
            'Content-Type': 'text/plain',
            'Access-Control-Allow-Origin': '*',
            'Access-Control-Allow-Methods': '*',
        }, headers.get('Origin', 'undefined').encode()),
    }

    # We just need to test XHR; fetch is already covered by test_ext_secfetch.py.
    def check_xhr(self, manifest_version):
        extension = self.load_extension(
            manifest={
                'manifest_version': manifest_version,
                'granted_host_permissions': True,
                'host_permissions': [
                    'http://example.net/',
                    'http://example.com/',
                    # "http://example.org/" is intentionally missing.
                ],
                'content_scripts': [{
                    'matches': ['http://example.com/dummy'],
                    'run_at': 'document_end',
                    'js': ['contentscript.js'],
                }],
            },
            files={'contentscript.js': f'({CONTENT_SCRIPT.source})({manifest_version})'})
        extension.startup()
        page = self.open_tab('http://example.com/dummy')
        extension.await_message('done')
        self.browser.close_target(page)
        extension.unload()

    def test_01_XHR_MV2(self):
        self.check_xhr(2)

    def test_02_XHR_MV3(self):
        self.check_xhr(3)
