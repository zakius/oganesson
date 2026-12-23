"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_background_page_dpi.html.

The add-on's code is Firefox's, as it is. The mochitest's own window is a page
in a tab here. Firefox's pref layout.css.devPixelsPerPx is this browser's
--force-device-scale-factor, so that task has a browser of its own. Left out:
test_dpi_os_zoom, which mocks the desktop's text size with Gecko's pref
ui.textScaleFactor; Chromium's --force-device-scale-factor stands for both.
"""

from extension_test_utils import JS, FirefoxTest


class BackgroundPageDpiTest(FirefoxTest):
    ratio = 1

    def dpi_matches(self, description):
        extension = self.load_extension(background=JS('''function() {
      browser.test.sendMessage("dpi", window.devicePixelRatio);
    }'''))
        extension.startup()
        dpi = extension.await_message('dpi')
        extension.unload()

        page = self.open_tab('about:blank')
        self.addCleanup(self.browser.close_target, page)
        window_dpi = page.eval('window.devicePixelRatio')
        self.assertEqual(window_dpi, self.ratio, "the test's own scale")
        self.is_(dpi, window_dpi, 'DPI in a background page should match DPI in primary '
                                  f'chrome page {description}')

    def test_01_dpi_simple(self):
        self.dpi_matches('by default')


class BackgroundPageScaledDpiTest(BackgroundPageDpiTest):
    ratio = 1.5
    browser_args = (*FirefoxTest.browser_args, '--force-device-scale-factor=1.5')

    def test_01_dpi_simple(self):
        self.dpi_matches('with devPixelsPerPx')
