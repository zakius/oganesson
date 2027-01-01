"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_json_api.js.

The page and the content script are Firefox's, as they are."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import html


class ContentScriptJsonApiTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/dummy': html('''<script>
      // Clobber the JSON API to allow us to confirm that the page's value for
      // the "JSON" object does not affect the content script's JSON API.
      window.JSON = new String("overridden by page");
      window.objFromPage = { serializeMe: "thanks" };
      window.objWithToJSON = { toJSON: () => "toJSON ran", should_not_see: 1 };
      </script>
    ''')}

    def check_json(self, manifest_version):
        extension = self.load_extension(
            manifest={
                'manifest_version': manifest_version,
                'host_permissions': ['http://example.com/'],
                'content_scripts': [{
                    'matches': ['http://example.com/dummy'],
                    'run_at': 'document_end',
                    'js': ['contentscript.js'],
                }],
            },
            files={'contentscript.js': JS('''() => {
        let json = `{"a":[123,true,null]}`;
        browser.test.assertEq(
          JSON.stringify({ a: [123, true, null] }),
          json,
          "JSON.stringify with basic values"
        );
        let parsed = JSON.parse(json);
        browser.test.assertTrue(
          parsed instanceof Object,
          "Parsed JSON is an Object"
        );
        browser.test.assertTrue(
          parsed.a instanceof Array,
          "Parsed JSON has an Array"
        );
        browser.test.assertEq(
          JSON.stringify(parsed),
          json,
          "JSON.stringify for parsed JSON returns original input"
        );
        browser.test.assertEq(
          JSON.stringify({ toJSON: () => "overridden", hideme: true }),
          `"overridden"`,
          "JSON.parse with toJSON method"
        );

        browser.test.assertEq(
          JSON.stringify(window.wrappedJSObject.objFromPage),
          `{"serializeMe":"thanks"}`,
          "JSON.parse with value from the page"
        );

        browser.test.assertEq(
          JSON.stringify(window.wrappedJSObject.objWithToJSON),
          `"toJSON ran"`,
          "JSON.parse with object with toJSON method from the page"
        );

        browser.test.assertTrue(JSON === globalThis.JSON, "JSON === this.JSON");
        browser.test.assertTrue(JSON === window.JSON, "JSON === window.JSON");
        browser.test.assertEq(
          "overridden by page",
          window.wrappedJSObject.JSON.toString(),
          "page's JSON object is still the original value (overridden by page)"
        );
        browser.test.sendMessage("done");
      }''')})
        extension.startup()
        page = self.open_tab('http://example.com/dummy')
        extension.await_message('done')
        self.browser.close_target(page)
        extension.unload()

    def test_mv2(self):
        self.check_json(2)

    def test_mv3(self):
        self.check_json(3)
