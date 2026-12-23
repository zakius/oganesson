"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_printPreview.js.

The add-on's code is Firefox's, as it is. http://example.net/ is a local
server. The print preview is the page of Chromium's print dialog,
chrome://print, for Firefox's preview browser, and the test closes it as its
Cancel button does."""

from extension_test_utils import JS, FirefoxTest
from harness import wait_for


class TabsPrintPreviewTest(FirefoxTest):
    hosts = ('example.net',)
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<title>mochitest index /</title>')}

    def has_preview(self):
        return any('chrome://print' in target['url'] for target in self.browser.targets())

    def test_01_print_preview(self):
        tab = self.open_tab('http://example.net/')
        extension = self.load_extension(
            manifest={'permissions': ['tabs']},
            background=JS('''async function () {
      await browser.tabs.printPreview();
      browser.test.assertTrue(true, "print preview entered");
      browser.test.notifyPass("tabs.printPreview");
    }'''))
        self.assertFalse(self.has_preview(), "There shouldn't be any print preview browser")
        extension.startup()

        # Ensure we're showing the preview...
        preview = self.browser.page('chrome://print')
        wait_for(lambda: preview.eval('document.readyState') == 'complete', what='the preview')
        # After the answer to this eval(), which the closed page couldn't give.
        preview.eval('''setTimeout(() => {
          chrome.send("closePrintPreviewDialog");
          chrome.send("dialogClose");
        }), 0''')
        # Wait for the preview to go away
        wait_for(lambda: not self.has_preview(), what='the preview to close')

        extension.await_finish('tabs.printPreview')
        extension.unload()
        self.browser.close_target(tab)
