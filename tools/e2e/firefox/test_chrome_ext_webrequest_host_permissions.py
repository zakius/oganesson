"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_chrome_ext_webrequest_host_permissions.html.

The add-ons' code is Firefox's, as it is. The test's own page is the one that
opens the windows. Left out: test_webRequest_filter_permissions_warning, a
console warning ("filter doesn't overlap with host permissions") that this
browser doesn't have."""

from extension_test_utils import JS
from firefox.head import png
from firefox.head_mochitest import HTML
from firefox.head_webrequest import WebRequestTest

CHROME_DIR = '/chrome/toolkit/components/extensions/test/mochitest'
IMAGE = (200, {'Content-Type': 'image/png', 'Cache-Control': 'no-store'}, png(10))


class WebRequestHostPermissionsTest(WebRequestTest):
    routes = {
        f'{CHROME_DIR}/file_with_images.html': (200, HTML, b'''<!doctype html>
<html>
<head>
  <meta charset="utf-8">
</head>
<body>
  <img src="https://example.com/chrome/toolkit/components/extensions/test/mochitest/file_image_good.png">
  <img src="http://mochi.test:8888/chrome/toolkit/components/extensions/test/mochitest/file_image_great.png">
</body>
</html>
'''),
        f'{CHROME_DIR}/file_image_good.png': IMAGE,
        f'{CHROME_DIR}/file_image_great.png': IMAGE,
    }

    def test_01_webRequest_host_permissions(self):
        def load(permission):
            extension = self.load_extension(
                manifest={'permissions': ['webRequest', permission]},
                background=JS(r'''function background() {
    function png(details) {
      browser.test.sendMessage("png", details.url);
    }
    browser.webRequest.onBeforeRequest.addListener(png, {urls: ["*://*/*.png"]});
    browser.test.sendMessage("ready");
  }'''))
            extension.startup()
            extension.await_message('ready')
            return extension

        all_urls = load('<all_urls>')
        example = load('https://example.com/')
        mochi_test = load('http://mochi.test/')

        def check(origin, extension, image, message):
            win = self.open_tab(f'{origin}{CHROME_DIR}/file_with_images.html')
            urls = [all_urls.await_message('png').rsplit('_', 1)[-1] for _ in range(2)]
            self.is_(sorted(urls), ['good.png', 'great.png'],
                     '<all_urls> permission gets to see both images')
            self.assertTrue(extension.await_message('png').endswith(image), message)
            self.browser.close_target(win)

        check('https://example.com', example, 'good.png',
              'example permission sees same-origin example.com image')
        check('http://mochi.test:8888', mochi_test, 'great.png',
              'mochi.test permission sees same-origin mochi.test image')

        all_urls.unload()
        example.unload()
        mochi_test.unload()
