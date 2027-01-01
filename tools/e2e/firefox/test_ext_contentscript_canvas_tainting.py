"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_canvas_tainting.js.

Reading as the page needs wrappedJSObject (dubna#100). The HTTP image
loads without Firefox's mixed-content pref, but img.decode() stays
pending in the background page. Start the content script before waiting
for the background so it still checks the cross-origin pixel. The
errors are Chromium's, where Firefox says "The operation is insecure".
"""

import base64

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import html, start_with_error_reports

PAGE = 'http://green.example.com/pixel.html'
SCRIPTS = [{'matches': [PAGE], 'js': ['cs.js']}]
READ_IMAGE = '''async function canReadFromCrossOriginImage() {
    let canvas = document.createElement("canvas");
    let ctx = canvas.getContext("2d");
    document.body.appendChild(canvas);
    let img = document.createElement("img");
    img.src = "http://red.example.com/data/pixel_red.gif";
    await img.decode();
    ctx.drawImage(img, 0, 0, 1, 1);

    try {
      let { data } = ctx.getImageData(0, 0, 1, 1);
      browser.test.assertEq(
        data.slice(0, 3).join(),
        "255,0,0",
        "Expected canvas data when read"
      );
      return true;
    } catch (e) {
      browser.test.assertEq(
        e.message,
        "Failed to execute 'getImageData' on 'CanvasRenderingContext2D': The canvas has been tainted by cross-origin data.",
        "Expected error message when canvas read fails."
      );
      return false;
    }
  }'''


class CanvasTaintingTest(FirefoxTest):
    hosts = ('green.example.com', 'red.example.com')
    routes = {
        '/pixel.html': html('''<!DOCTYPE html>
    <script>
      function readByWeb() {
        let ctx = document.querySelector("canvas").getContext("2d");
        let {data} = ctx.getImageData(0, 0, 1, 1);
        return data.slice(0, 3).join();
      }
    </script>'''),
        '/data/pixel_green.gif': (200, {'Content-Type': 'image/gif'},
                                  base64.b64decode('R0lGODlhAQABAIABAAD/AAAAACwAAAAAAQABAAACAkQBADs=')),
        '/data/pixel_red.gif': (200, {'Content-Type': 'image/gif'},
                                base64.b64decode('R0lGODlhAQABAIABAP8AAAAAACwAAAAAAQABAAACAkQBADs=')),
    }

    def test_contentscript_canvas_tainting(self):
        extension = self.load_extension(
            manifest={'content_scripts': SCRIPTS},
            files={'cs.js': JS('''async function contentScript() {
    let canvas = document.createElement("canvas");
    let ctx = canvas.getContext("2d");
    document.body.appendChild(canvas);

    function draw(url) {
      return new Promise(resolve => {
        let img = document.createElement("img");
        img.onload = () => {
          ctx.drawImage(img, 0, 0, 1, 1);
          resolve();
        };
        img.src = url;
      });
    }

    function readByExt() {
      let { data } = ctx.getImageData(0, 0, 1, 1);
      return data.slice(0, 3).join();
    }

    let readByWeb = window.wrappedJSObject.readByWeb;

    // Test reading after drawing an image from the same origin as the web page.
    await draw("http://green.example.com/data/pixel_green.gif");
    browser.test.assertEq(
      readByWeb(),
      "0,255,0",
      "Content can read same-origin image"
    );
    browser.test.assertEq(
      readByExt(),
      "0,255,0",
      "Extension can read same-origin image"
    );

    // Test reading after drawing a blue pixel data URI from extension content script.
    await draw(
      "data:image/gif;base64,R0lGODlhAQABAIABAAAA/wAAACwAAAAAAQABAAACAkQBADs="
    );
    browser.test.assertThrows(
      readByWeb,
      /canvas has been tainted by cross-origin data/,
      "Content can't read extension's image"
    );
    browser.test.assertEq(
      readByExt(),
      "0,0,255",
      "Extension can read its own image"
    );

    // Test after tainting the canvas with an image from a third party domain.
    await draw("http://red.example.com/data/pixel_red.gif");
    browser.test.assertThrows(
      readByWeb,
      /canvas has been tainted by cross-origin data/,
      "Content can't read third party image"
    );
    browser.test.assertThrows(
      readByExt,
      /canvas has been tainted by cross-origin data/,
      "Extension can't read fully tainted"
    );

    // Test canvas is still fully tainted after drawing extension's data: image again.
    await draw(
      "data:image/gif;base64,R0lGODlhAQABAIABAAAA/wAAACwAAAAAAQABAAACAkQBADs="
    );
    browser.test.assertThrows(
      readByWeb,
      /canvas has been tainted by cross-origin data/,
      "Canvas still fully tainted for content"
    );
    browser.test.assertThrows(
      readByExt,
      /canvas has been tainted by cross-origin data/,
      "Canvas still fully tainted for extension"
    );

    browser.test.sendMessage("done");
  }''')})
        start_with_error_reports(extension, 'cs.js')
        page = self.open_tab(PAGE)
        extension.await_message('done')
        self.browser.close_target(page)
        extension.unload()

    def all_urls_permission(self, version):
        extension = self.load_extension(
            manifest={
                'manifest_version': version,
                'host_permissions': ['<all_urls>'],
                'content_scripts': SCRIPTS,
            },
            allow_insecure_requests=version == 3,
            background=JS('''async function background(canReadFromCrossOriginImage) {
    browser.runtime.onInstalled.addListener(async () => {
      browser.test.assertTrue(
        await canReadFromCrossOriginImage(),
        "Background script can read from canvas with <all_urls>"
      );
      browser.test.sendMessage("done:bg");
    });
  }''', READ_IMAGE),
            files={'cs.js': JS('''async function contentScript(canReadFromCrossOriginImage) {
    // In MV3 it could be reasonable to assertFalse here, if we want to reduce
    // the power of host permissions in MV3, see bug 2032951.
    browser.test.assertTrue(
      await canReadFromCrossOriginImage(),
      "Content script can read from canvas with <all_urls>"
    );
    browser.test.sendMessage("done:contentscript");
  }''', READ_IMAGE)})
        extension.startup()
        page = self.open_tab(PAGE)
        extension.await_message('done:contentscript')
        self.browser.close_target(page)
        extension.await_message('done:bg', timeout=10)
        extension.unload()

    def test_all_urls_permission_mv2(self):
        self.all_urls_permission(2)

    def test_all_urls_permission_mv3(self):
        self.all_urls_permission(3)
