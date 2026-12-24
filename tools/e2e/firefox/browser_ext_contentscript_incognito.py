"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_contentscript_incognito.js.

The add-on's code is Firefox's, as it is. The page loads in the private
window's first tab, whose console the test reads. Popups without a click are
allowed, as mochitest's prefs allow them."""

from extension_test_utils import JS, FirefoxTest
from firefox.head import close_window, open_private_window, window_of
from firefox.head_mochitest import MochitestTest


class ContentScriptIncognitoTest(MochitestTest):
    browser_args = (*FirefoxTest.browser_args, '--disable-popup-blocking')

    def test_contentscript_window_open_does_not_crash(self):
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={'content_scripts': [
                {'matches': ['https://example.com/*'], 'js': ['test_window_open.js']}]},
            files={'test_window_open.js': JS('''function () {
        const newWin = window.open();
        browser.test.log("calling window.open did not triggered a crash");
        browser.test.sendMessage("window-open-called", !!newWin);
      }''')})
        extension.startup()

        page = open_private_window(self)
        self.watch(page)
        window = window_of(self, page)
        page.call('Page.navigate', url='https://example.com/')
        self.assertTrue(extension.await_message('window-open-called'),
                        'Content script successfully open a new window')

        extension.unload()
        close_window(self, window)
