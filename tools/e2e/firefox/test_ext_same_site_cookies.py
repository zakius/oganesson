"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_same_site_cookies.js.

The add-on's code is Firefox's, but for the server's paths, which stand for
Firefox's query strings, and for the image's src: Firefox sets it through
wrappedJSObject, which this browser doesn't have."""

import base64

from extension_test_utils import JS, FirefoxTest

IMG_BYTES = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAUAAAAFCAYAAACNbyblAAAAHElEQVQI12'
    'P4//8/w38GIAXDIBKE0DHxgljNBAAO9TXL0Y4OHwAAAABJRU5ErkJggg==')

NO_CACHE = {'Cache-Control': 'no-cache'}

BACKGROUND = JS(r'''function background() {
  browser.test.onMessage.addListener(msg => {
    if (msg === "verify-same-site-cookie-moz-extension") {
      let xhr = new XMLHttpRequest();
      try {
        xhr.open(
          "GET",
          "http://example.com/same_site_cookies?loadXHR",
          true
        );
        xhr.onload = function () {
          browser.test.assertEq(
            "myKey=mySameSiteExtensionCookie",
            xhr.responseText,
            "cookie should be accessible from moz-extension context"
          );
          browser.test.sendMessage("same-site-cookie-test-done");
        };
        xhr.onerror = function () {
          browser.test.fail("xhr onerror");
          browser.test.sendMessage("same-site-cookie-test-done");
        };
      } catch (e) {
        browser.test.fail("xhr failure: " + e);
      }
      xhr.send();
    }
  });
}'''.replace(
    'same_site_cookies?loadXHR', 'same_site_cookies/loadXHR'))

CONTENT_SCRIPT = JS(r'''function () {
  let myImage = document.createElement("img");
  // Set the src via wrappedJSObject so the load is triggered with the
  // content page's principal rather than ours.
  myImage.wrappedJSObject.setAttribute(
    "src",
    "http://example.com/same_site_cookies?loadImage" + Math.random()
  );
  myImage.onload = function () {
    browser.test.log("image onload");
    browser.test.sendMessage("image-loaded-and-same-site-cookie-set");
  };
  myImage.onerror = function () {
    browser.test.log("image onerror");
  };
  document.body.appendChild(myImage);
}'''.replace(
    'same_site_cookies?loadImage', 'same_site_cookies/loadImage?').replace(
    'myImage.wrappedJSObject.', 'myImage.'))


class SameSiteCookiesTest(FirefoxTest):
    # Description of the test:
    # (1) We load an image from example.com which sets a same site cookie
    # (2) We have the web extension perform an XHR request to example.com
    # (3) We verify the web-extension can access the same-site cookie
    hosts = ('example.com',)
    routes = {
        '/same_site_cookies/loadWin': (
            200, {**NO_CACHE, 'Content-Type': 'text/html'},
            b'<html><body>dummy page setting a same-site cookie</body></html>'),
        '/same_site_cookies/loadImage': (
            200, {**NO_CACHE, 'Content-Type': 'image/png',
                  'Set-Cookie': 'myKey=mySameSiteExtensionCookie; samesite=strict'},
            IMG_BYTES),
        '/same_site_cookies/loadXHR': lambda headers: (
            200, {**NO_CACHE, 'Content-Type': 'text/plain'},
            headers.get('Cookie', 'noCookie').encode()),
    }

    def test_01_webRequest_same_site_cookie_access(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['http://example.com/*'],
                'content_scripts': [
                    {
                        'matches': ['http://example.com/*'],
                        'run_at': 'document_end',
                        'js': ['content_script.js'],
                    },
                ],
            },
            background=BACKGROUND,
            files={
                'content_script.js': CONTENT_SCRIPT,
            })
        extension.startup()

        content_page = self.open_tab('http://example.com/same_site_cookies/loadWin')
        extension.await_message('image-loaded-and-same-site-cookie-set')

        extension.send_message('verify-same-site-cookie-moz-extension')
        extension.await_message('same-site-cookie-test-done')

        self.browser.close_target(content_page)
        extension.unload()
