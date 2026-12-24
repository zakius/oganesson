"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_runtime_id.js.

The add-on's code is Firefox's, as it is. runtime.id is this browser's
extension ID, not the Gecko ID that Firefox gives (dubna's
webextensions/README.md)."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_mochitest import HTML, PAGES

BACKGROUND = JS(r'''function background() {
  browser.test.sendMessage("background-id", browser.runtime.id);
}''')

CONTENT_SCRIPT = JS(r'''function () {
  browser.test.sendMessage("content-id", browser.runtime.id);
}''')


class RuntimeIdTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/data/file_sample.html': (200, HTML, PAGES['file_sample.html'].encode())}

    def test_01_runtime_id(self):
        extension = self.load_extension(
            manifest={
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

        background_id = extension.await_message('background-id')
        self.is_(background_id, extension.id, 'runtime.id from background script is correct')

        content_id = extension.await_message('content-id')
        self.is_(content_id, extension.id, 'runtime.id from content script is correct')

        self.browser.close_target(content_page)
        extension.unload()
