"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_background_teardown.js.

The add-on's code is Firefox's, as it is. Firefox records its
ExtensionContexts, which load and unload with the background page. Here the
page tells the same: its messages say that it loads once at each start, always
at the same URL, and the browser's DevTools targets that one background is
there while the add-on runs, and none after its unload.
"""

from extension_test_utils import JS, FirefoxTest
from harness import wait_for


class BackgroundTeardownTest(FirefoxTest):

    def backgrounds(self, extension):
        """The URLs of the add-on's background pages."""
        return [t['url'] for t in self.browser.targets()
                if t['url'].startswith(f'chrome-extension://{extension.id}/')
                and t['type'] == 'background_page']

    def test_01_background_reload_and_unload(self):
        extension = self.load_extension(background=JS('''function background() {
      browser.test.onMessage.addListener(msg => {
        browser.test.assertEq("reload-background", msg);
        location.reload();
      });
      browser.test.sendMessage("background-url", location.href);
    }'''))

        extension.startup()
        background_url = extension.await_message('background-url')
        self.assertEqual(background_url, f'moz-extension://{extension.id}/_generated_background_page.html')
        native_url = f'chrome-extension://{extension.id}/_generated_background_page.html'
        self.assertEqual(self.backgrounds(extension), [native_url],
                         'The ExtensionContext should be the background page')

        extension.send_message('reload-background')
        self.assertEqual(extension.await_message('background-url'), background_url,
                         'ExtensionContext URL = background')
        self.assertEqual(self.backgrounds(extension), [native_url],
                         'Create new ExtensionContext for background page')

        # A third load would leave a message that no one awaits.
        extension.unload()

        wait_for(lambda: not self.backgrounds(extension),
                 what='the background page to go after the extension unloads')
