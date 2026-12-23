"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_background_file_invalid.js.

The add-on's code is Firefox's, as it is. Left out: `backgroundState`, a Gecko
internal; Firefox's own comments call its value here questionable.
"""

from extension_test_utils import JS, FirefoxTest


class BackgroundFileInvalidTest(FirefoxTest):

    def test_01_missing_background_file(self):
        extension = self.load_extension(
            manifest={
                'background': {'page': 'non_existing_background_page.html'},
            },
            files={
                'tab.html': '<script src="tab.js"></script>',
                'tab.js': JS('''async () => {
        browser.test.assertEq(
          browser.extension.getBackgroundPage(),
          null,
          "extension.getBackgroundPage() is null"
        );
        browser.test.assertEq(
          await browser.runtime.getBackgroundPage(),
          null,
          "runtime.getBackgroundPage() is null"
        );
        browser.test.sendMessage("done");
      }'''),
            })
        # The missing page has no test API that would report its load.
        extension.ready = True
        extension.startup()

        content_page = self.open_tab(f'chrome-extension://{extension.id}/tab.html')
        extension.await_message('done')
        self.browser.close_target(content_page)

        extension.unload(check=False)
