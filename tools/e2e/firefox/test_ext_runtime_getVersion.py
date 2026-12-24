"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_runtime_getVersion.js.

The add-on's code is Firefox's, with the version as a value: Firefox's scripts
name the test's own constant `version`, which an add-on doesn't have. A
message tells that the content script's check ran."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_mochitest import HTML, PAGES

BACKGROUND = JS(r'''function background() {
  browser.test.assertEq(
    browser.runtime.getVersion(),
    "1.2.3",
    "runtime.getVersion() from background script is correct"
  );
}''')

CONTENT_SCRIPT = JS(r'''function () {
  browser.test.assertEq(
    browser.runtime.getVersion(),
    "1.2.3",
    "runtime.getVersion() from content script is correct"
  );
  browser.test.sendMessage("content-script-checked");
}''')


class RuntimeGetVersionTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/data/file_sample.html': (200, HTML, PAGES['file_sample.html'].encode())}

    def test_01_runtime_getVersion(self):
        extension = self.load_extension(
            manifest={
                'version': '1.2.3',
                'content_scripts': [{
                    'matches': ['http://example.com/data/file_sample.html'],
                    'js': ['content_script.js'],
                }],
            },
            background=BACKGROUND,
            files={
                'content_script.js': CONTENT_SCRIPT,
            })

        extension.startup()

        content_page = self.open_tab('http://example.com/data/file_sample.html')
        extension.await_message('content-script-checked')

        self.browser.close_target(content_page)
        extension.unload()
