"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_notifications_useSystemBackend_false.js.

Chromium renders the notification in a MessagePopupView. Its icon is a
ProportionalImageView only after successful decoding. Read the decoded
size and pixels from the binding’s canvas, and check the popup itself. Firefox's second decode in
alert.xhtml, the image element's src and Gecko's chrome: console message
are internal to its alert window. The browser has no alert.xhtml."""

import base64

from extension_test_utils import JS, FirefoxTest
from firefox import head
from harness import wait_for

DATA = 'iVBORw0KGgoAAAANSUhEUgAAAAUAAAAFCAYAAACNbyblAAAADElEQVQImWNgoBMAAABpAAFEI8ARAAAAAElFTkSuQmCC'


class NotificationIconTest(FirefoxTest):
    routes = {'/test_http_icon.png': (200, {'Content-Type': 'image/png'}, base64.b64decode(DATA))}

    def check_icon(self, url, expected=True):
        extension = self.load_extension(
            manifest={'permissions': ['notifications']},
            background=JS('''function background() {
    function createBlobUrlForTest() {
      const imgData = Uint8Array.fromBase64(
        // PNG image of size 5x5. test_blob_icon will verify the width.
        "iVBORw0KGgoAAAANSUhEUgAAAAUAAAAFCAYAAACNbyblAAAADElEQVQImWNgoBMAAABpAAFEI8ARAAAAAElFTkSuQmCC"
      );
      const blob = new Blob([imgData], { type: "image/png" });
      return URL.createObjectURL(blob);
    }
    browser.test.onMessage.addListener(async (msg, iconUrl) => {
      browser.test.assertEq("iconUrl", msg, "Expected message");

      if (iconUrl == "blob:REPLACE_WITH_REAL_URL_IN_TEST") {
        iconUrl = createBlobUrlForTest();
      }
      if (iconUrl === "moz-extension:REPLACE_WITH_REAL_URL_IN_TEST") {
        iconUrl = browser.runtime.getURL("5x5.png");
      }

      let shownPromise = new Promise(resolve => {
        browser.notifications.onShown.addListener(resolve);
      });
      let closedPromise = new Promise(resolve => {
        browser.notifications.onClosed.addListener(resolve);
      });
      let createdId = await browser.notifications.create("notifid", {
        iconUrl,
        type: "basic",
        title: "title",
        message: "msg",
      });
      let shownId = await shownPromise;
      browser.test.assertEq(createdId, shownId, "ID of shown notification");
      browser.test.sendMessage("notification_shown");
      let closedId = await closedPromise;
      browser.test.assertEq(createdId, closedId, "ID of closed notification");
      browser.test.assertEq(
        "{}",
        JSON.stringify(await browser.notifications.getAll()),
        "no notifications left"
      );
      browser.test.sendMessage("notification_closed");
    });
  }'''),
            files={'5x5.png': base64.b64decode(DATA)})
        wait_for(lambda: not self.browser.views('MessagePopupView'), what='previous alert to close')
        extension.startup()
        page = self.browser.extension_background(extension.id)
        # image_util.js decodes the icon on a canvas in this background.
        # Observe the actual pixels passed to notifications.create.
        page.eval('''const read = CanvasRenderingContext2D.prototype.getImageData;
            CanvasRenderingContext2D.prototype.getImageData = function(...args) {
              const pixels = read.apply(this, args);
              globalThis.decoded = [pixels.width, pixels.height, ...pixels.data];
              return pixels;
            }; 0''')
        extension.send_message('iconUrl', url)
        extension.await_message('notification_shown')
        self.browser.wait_view('MessagePopupView')
        icons = [icon for icon in self.browser.views('ProportionalImageView') if icon.visible]
        self.is_(len(icons), int(expected), 'Decoded notification icon')
        if icons and expected:
            x, y = icons[0].center
            pixels = head.screen_pixels(self, x - 3, y - 3, 7, 7)
            self.assertEqual(len({pixel for row in pixels for pixel in row}), 1, 'Transparent 5x5 icon')
        self.is_(page.eval('globalThis.decoded'), [5, 5] + [0] * 100 if expected else None,
                 'The decoded image matches the 5x5 transparent PNG')
        page.eval('browser.notifications.clear("notifid")')
        page.close()
        extension.await_message('notification_closed')
        extension.unload()

    def test_http_icon(self):
        self.check_icon(self.server.url('/test_http_icon.png'))
        self.assertEqual(self.server.requests.count('/test_http_icon.png'), 1)

    def test_data_icon(self):
        self.check_icon('data:image/png;base64,' + DATA)

    def test_blob_icon(self):
        self.check_icon('blob:REPLACE_WITH_REAL_URL_IN_TEST')

    def test_moz_extension_icon(self):
        self.check_icon('moz-extension:REPLACE_WITH_REAL_URL_IN_TEST')

    def test_forbidden_chrome_icon(self):
        self.check_icon('chrome://branding/content/icon64.png', False)
