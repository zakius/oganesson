"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_capture_blur.js.

about:addons is chrome://extensions here. Keep the data: check without
activeTab and both internal-page checks, including the 1px placeholders."""

from extension_test_utils import JS, FirefoxTest


class TabsCaptureBlurTest(FirefoxTest):

    def capture(self, background, url='chrome://extensions/'):
        tab = self.open_tab(url)
        self.addCleanup(self.browser.close_target, tab)
        extension = self.load_extension(
            manifest={'permissions': ['<all_urls>']}, background=JS(background))
        extension.startup()
        extension.await_message('done', timeout=10)
        extension.unload()

    def test_capture_internal_page_blurred(self):
        self.capture('''async function () {
      async function assertBlurred(dataURL, label) {
        browser.test.assertTrue(
          dataURL.startsWith("data:image/png;"),
          `${label} returns PNG by default (blurred)`
        );
        let img = new Image();
        img.src = dataURL;
        await img.decode();
        browser.test.assertTrue(
          img.width <= 300,
          `${label}: width ${img.width} is at most 300`
        );
        browser.test.assertTrue(
          img.height <= 300,
          `${label}: height ${img.height} is at most 300`
        );
      }

      await assertBlurred(
        await browser.tabs.captureVisibleTab(),
        "captureVisibleTab"
      );

      let [activeTab] = await browser.tabs.query({
        active: true,
        currentWindow: true,
      });
      await assertBlurred(
        await browser.tabs.captureTab(activeTab.id),
        "captureTab"
      );

      browser.test.sendMessage("done");
    }''')

    def test_capture_visible_tab_internal_page_rect_returns_placeholder(self):
        self.capture('''async function () {
        const rect = { x: 0, y: 0, width: 100, height: 100 };

        let png = await browser.tabs.captureVisibleTab({ rect });
        browser.test.assertTrue(
          png.startsWith("data:image/png;"),
          "Internal page rect capture returns PNG placeholder by default"
        );
        let pngImg = new Image();
        pngImg.src = png;
        await pngImg.decode();
        browser.test.assertEq(1, pngImg.width, "PNG placeholder is 1px wide");
        browser.test.assertEq(1, pngImg.height, "PNG placeholder is 1px tall");

        let jpeg = await browser.tabs.captureVisibleTab({
          format: "jpeg",
          rect,
        });
        browser.test.assertTrue(
          jpeg.startsWith("data:image/jpeg;"),
          "Internal page rect capture returns JPEG placeholder when format=jpeg"
        );
        let jpegImg = new Image();
        jpegImg.src = jpeg;
        await jpegImg.decode();
        browser.test.assertEq(1, jpegImg.width, "JPEG placeholder is 1px wide");
        browser.test.assertEq(
          1,
          jpegImg.height,
          "JPEG placeholder is 1px tall"
        );

        browser.test.sendMessage("done");
      }''')

    def test_capture_visible_tab_null_principal_full_quality(self):
        self.capture('''async function () {
      let dataURL = await browser.tabs.captureVisibleTab();

      browser.test.assertTrue(
        dataURL.startsWith("data:image/png;"),
        "Null principal page capture returns PNG (full quality path active)"
      );

      let img = new Image();
      img.src = dataURL;
      await img.decode();

      browser.test.assertTrue(
        img.width > 300 || img.height > 300,
        `Normal page capture (${img.width}x${img.height}) is not blurred`
      );

      browser.test.sendMessage("done");
    }''', "data:text/html,<body style='background:green'>test</body>")
