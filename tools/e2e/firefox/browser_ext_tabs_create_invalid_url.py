"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_create_invalid_url.js.

The add-on's code is Firefox's, as it is.

Left out: file: URLs, also in view-source: and jar:. Chromium refuses them too,
unless the user gives the add-on access to files, with its own error."""

from extension_test_utils import JS
from firefox.head_tabs import TabsTest

DATA_URL_PAGE = '''data:text/html,
    <!DOCTYPE html>
    <html>
      <head>
        <meta charset="utf-8">
      </head>
      <body>
        <h1>data url page</h1>
      </body>
    </html>'''


class TabsCreateInvalidUrlTest(TabsTest):

    def test_01_invalid_url_in_tabs_create(self):
        extension = self.load_extension(
            manifest={'permissions': ['tabs']},
            background=JS('''function () {
      async function testInvalidUrl(tabsCreateURL) {
        let promise = browser.tabs.create({ url: tabsCreateURL });
        promise.then(tab => {
          // Remove the opened tab is any.
          browser.tabs.remove(tab);
        });
        await browser.test.assertRejects(
          promise,
          /Illegal URL/,
          `Should get rejection for tabs.create with: ${tabsCreateURL}`
        );
        browser.test.sendMessage("created");
      }
      browser.test.onMessage.addListener((msg, tabsCreateURL) => {
        browser.test.assertEq(msg, "create", `tabs.create: ${tabsCreateURL}`);
        testInvalidUrl(tabsCreateURL);
      });
    }'''))
        extension.startup()
        for url in ('about:addons',
                    "javascript:console.log('tabs.update execute javascript')",
                    DATA_URL_PAGE):
            extension.send_message('create', url)
            extension.await_message('created')
        extension.unload()
