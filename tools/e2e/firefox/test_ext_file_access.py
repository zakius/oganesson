"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_file_access.js.

Use the file access switch in chrome://extensions. Unpacked add-ons
start with it on, and changing it reloads the background. Dispatch the
two halves of the background task on either side of that reload. Fetch
rejects with Chromium's network error. Keep Firefox's content.fetch and
content.XMLHttpRequest calls and the second add-on with no file access."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import DATA, developer_private
from harness import wait_for


class FileAccessTest(FirefoxTest):
    hosts = ('example.net',)

    def setUp(self):
        super().setUp()
        self.dummy = self.browser.root / 'dummy_page.html'
        self.dummy.write_text('<!DOCTYPE html><html><body><p>Page</p></body></html>')
        (self.browser.root / 'file_sample.html').write_text(DATA['file_sample.html'])
        self.denied = self.content_script('''() => {
        browser.test.fail("Should not run without internal file permission");
      }''')
        self.file_access(self.denied, False)

    def file_access(self, extension, allowed):
        extension.ready = False
        developer_private(self, 'updateExtensionConfiguration',
                          {'extensionId': extension.id, 'fileAccess': allowed})
        def reloaded():
            info = self.browser.extension_info(extension.id)
            return info['state'] == 'ENABLED' and info['fileAccess']['isActive'] == allowed

        wait_for(reloaded, what='the file access switch after reloading the add-on')
        if extension.has_background():
            self.wait_reports(lambda: extension.ready, 'the reloaded background')

    def content_script(self, script, permissions=()):
        extension = self.load_extension(
            manifest={'permissions': list(permissions),
                      'content_scripts': [{'matches': ['file:///*'], 'js': ['content_script.js']}]},
            files={'content_script.js': JS(script)})
        extension.startup()
        return extension

    def test_no_content_scripts_without_permission(self):
        page = self.open_tab(self.dummy.as_uri())
        self.browser.close_target(page)
        self.denied.unload()

    def check_file(self, script, permissions=()):
        extension = self.content_script(script, permissions)
        page = self.open_tab(self.dummy.as_uri())
        self.addCleanup(self.browser.close_target, page)
        extension.await_message('done', timeout=10)
        extension.unload()

    def test_content_script_xhr_to_self(self):
        self.check_file('''async () => {
        let response = await fetch(document.URL);
        browser.test.assertEq(200, response.status, "expected load");
        let responseText = await response.text();
        browser.test.assertTrue(
          responseText.includes("<p>Page</p>"),
          `expected file content in response of ${response.url}`
        );

        // Now with content.fetch:
        response = await content.fetch(document.URL);
        browser.test.assertEq(200, response.status, "expected load (content)");

        browser.test.sendMessage("done");
      }''')

    def test_content_script_xhr_to_other_file_not_allowed(self):
        self.check_file('''async () => {
        let otherFileUrl = document.URL.replace(
          "dummy_page.html",
          "file_sample.html"
        );
        let x = new XMLHttpRequest();
        x.open("GET", otherFileUrl);
        await new Promise(resolve => {
          x.onloadend = resolve;
          x.send();
        });
        browser.test.assertEq(0, x.status, "expected error");
        browser.test.assertEq("", x.responseText, "request should fail");

        // Now with content.XMLHttpRequest.
        x = new content.XMLHttpRequest();
        x.open("GET", otherFileUrl);
        x.onloadend = () => {
          browser.test.assertEq(0, x.status, "expected error (content)");
          browser.test.sendMessage("done");
        };
        x.send();
      }''', ['file:///*'])

    def test_file_access_from_extension_page_not_allowed(self):
        extension = self.load_extension(
            manifest={'permissions': ['file:///*'], 'description': self.dummy.as_uri()},
            background='''browser.test.onMessage.addListener(async granted => {
      const FILE_DUMMY_URL = browser.runtime.getManifest().description;
      if (!granted) {
        await browser.test.assertRejects(
          fetch(FILE_DUMMY_URL),
          /Failed to fetch/,
          "block request to file from background page without internal permission"
        );
        browser.test.sendMessage("wait_for_internal_permission_granted");
        return;
      }

      await browser.test.assertRejects(
        fetch(FILE_DUMMY_URL),
        /Failed to fetch/,
        "block request to file from background page despite file permission"
      );

      // Regression test for bug 1420296 .
      await browser.test.assertRejects(
        fetch(FILE_DUMMY_URL, { mode: "same-origin" }),
        /Failed to fetch/,
        "block request to file from background page despite 'same-origin' mode"
      );

      browser.test.sendMessage("done");
    });''')
        extension.startup()
        self.file_access(extension, False)
        extension.send_message(False)
        extension.await_message('wait_for_internal_permission_granted')
        self.file_access(extension, True)
        extension.send_message(True)
        extension.await_message('done')
        extension.unload()

    def test_webrequest_from_file_principals(self):
        other = self.load_extension(
            manifest={'permissions': ['http://example.net/', 'webRequest']},
            background=JS('''function () {
      browser.webRequest.onBeforeRequest.addListener(
        details => {
          browser.test.fail(`Unexpected request from ${details.originUrl}`);
        },
        { urls: ["http://example.net/intercept_by_webRequest.js"] }
      );
    }'''))
        extension = self.load_extension(
            manifest={'permissions': ['<all_urls>', 'webRequest', 'webRequestBlocking'],
                      'web_accessible_resources': ['testDONE.html']},
            background=JS('''function () {
      browser.webRequest.onBeforeRequest.addListener(
        ({ originUrl }) => {
          browser.test.assertTrue(
            /^file:.*file_do_load_script_subresource.html/.test(originUrl),
            `expected script to be loaded from a local file (${originUrl})`
          );
          let redirectUrl = browser.runtime.getURL("testDONE.html");
          return {
            redirectUrl: `data:text/javascript,location.href='${redirectUrl}';`,
          };
        },
        { urls: ["http://example.net/intercept_by_webRequest.js"] },
        ["blocking"]
      );
    }'''),
            files={
                'testDONE.html': '<!DOCTYPE html><script src="testDONE.js"></script>',
                'testDONE.js': JS('''function () {
        browser.test.sendMessage("webRequest_redirect_completed");
      }'''),
            })
        other.startup()
        extension.startup()
        self.file_access(extension, False)
        path = self.browser.root / 'file_do_load_script_subresource.html'
        path.write_text('<!DOCTYPE html><body><script src="http://example.net/intercept_by_webRequest.js"></script>')
        page = self.open_tab(path.as_uri())
        try:
            extension.await_message('webRequest_redirect_completed', timeout=10)
        finally:
            self.browser.close_target(page)
        extension.unload()
        other.unload()
