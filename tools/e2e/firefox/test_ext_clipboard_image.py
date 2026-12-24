"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_clipboard_image.html.

The add-ons' code is Firefox's, with two lines more: Chromium pastes only into
an editable element that has the focus, and loads the pasted image after the
paste. resetClipboard() copies its text as the user does, with Ctrl+C in a
page's text field. The error for a wrong type is Chromium's longer one, which
names its parameter, type, and not Firefox's imageType.

Left out: test_setImageData_unsupported_on_android, since the harness runs a
desktop browser."""

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

FIELD = 'http://mochi.test:8888/field'
CHECK_IMAGE = r'''  async function backgroundScript(imageType) {
    async function verifyImage(img) {
      // Checks whether the image is a 1x1 red image.
      browser.test.assertEq(1, img.naturalWidth, "image width should match");
      browser.test.assertEq(1, img.naturalHeight, "image height should match");

      let canvas = document.createElement("canvas");
      canvas.width = 1;
      canvas.height = 1;
      let ctx = canvas.getContext("2d");
      ctx.drawImage(img, 0, 0); // Draw without scaling.
      let [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
      let expectedColor;
      if (imageType === "png") {
        expectedColor = [255, 0, 0];
      } else if (imageType === "jpeg") {
        expectedColor = [254, 0, 0];
      }
      browser.test.assertEq(expectedColor[0], r, "pixel should be red");
      browser.test.assertEq(expectedColor[1], g, "pixel should not contain green");
      browser.test.assertEq(expectedColor[2], b, "pixel should not contain blue");
      browser.test.assertEq(255, a, "pixel should be opaque");
    }

    let editable = document.body;
    editable.contentEditable = true;
    editable.focus();
    let file;
    await new Promise(resolve => {
      document.addEventListener("paste", function(event) {
        browser.test.assertEq(1, event.clipboardData.types.length, "expected one type");
        browser.test.assertEq("Files", event.clipboardData.types[0], "expected type");
        browser.test.assertEq(1, event.clipboardData.files.length, "expected one file");

        // After returning from the paste event, event.clipboardData is cleaned, so we
        // have to store the file in a separate variable.
        file = event.clipboardData.files[0];
        resolve();
      }, {once: true});

      document.execCommand("paste"); // requires clipboardWrite permission.
    });

    // When image data is copied, its first frame is decoded and exported to the
    // clipboard. The pasted result is always an unanimated PNG file, regardless
    // of the input.
    browser.test.assertEq("image/png", file.type, "expected file.type");

    // event.files[0] should be an accurate representation of the input image.
    {
      let img = new Image();
      await new Promise((resolve, reject) => {
        img.onload = resolve;
        img.onerror = () => reject(new Error(`Failed to load image ${img.src} of size ${file.size}`));
        img.src = URL.createObjectURL(file);
      });

      await verifyImage(img);
    }

    // This confirms that an image was put on the clipboard.
    // In contrast, when document.execCommand('copy') + clipboardData.setData
    // is used, then the 'paste' event will also have the image data (as tested
    // above), but the contentEditable area will be empty.
    {
      let imgs = editable.querySelectorAll("img");
      browser.test.assertEq(1, imgs.length, "should have pasted one image");
      if (!imgs[0].complete) {
        await new Promise((resolve, reject) => {
          imgs[0].onload = resolve;
          imgs[0].onerror = reject;
        });
      }
      await verifyImage(imgs[0]);
    }
    browser.test.sendMessage("tested image on clipboard");
  }'''
NO_PERMISSION = JS('''function background() {
      browser.test.assertEq(undefined, browser.clipboard,
                            "clipboard API requires the clipboardWrite permission.");
      browser.test.notifyPass();
    }''')
# A 1x1 red PNG image.
PNG = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABAQMAAAAl21bKAAAABlBMVEX/AAD///9BHTQRAAAACXBI"
       "WXMAAA7EAAAOxAGVKw4bAAAACklEQVQImWNgAAAAAgAB9HFkpgAAAABJRU5ErkJggg==")
# A 1x1 red JPEG image, created using: convert xc:red red.jpg.
# JPEG is lossy, and the red pixel value is actually #FE0000 instead of
# #FF0000 (also seen using: convert red.jpg text:-).
JPEG = ("/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAMCAgICAgMCAgIDAwMDBAYEBAQEBAgGBgUGCQgKCgkI"
        "CQkKDA8MCgsOCwkJDRENDg8QEBEQCgwSExIQEw8QEBD/2wBDAQMDAwQDBAgEBAgQCwkLEBAQEBAQ"
        "EBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBD/wAARCAABAAEDAREA"
        "AhEBAxEB/8QAFAABAAAAAAAAAAAAAAAAAAAACP/EABQQAQAAAAAAAAAAAAAAAAAAAAD/xAAVAQEB"
        "AAAAAAAAAAAAAAAAAAAHCf/EABQRAQAAAAAAAAAAAAAAAAAAAAD/2gAMAwEAAhEDEQA/ADoDFU3/"
        "2Q==")
COPY = '''async function background() {
      let b64data = "%s";
      let imageData = Uint8Array.from(atob(b64data), c => c.charCodeAt(0)).buffer;
      await browser.clipboard.setImageData(imageData, "%s");
      browser.test.sendMessage("Called setImageData");
    }'''
INVALID_IMAGE = JS('''async function background() {
      // This is a PNG image.
      let b64data = "%s";
      let pngImageData = Uint8Array.from(atob(b64data), c => c.charCodeAt(0)).buffer;
      await browser.test.assertRejects(
        browser.clipboard.setImageData(pngImageData, "jpeg"),
        "Data is not a valid jpeg image",
        "Image data that is not valid for the given type should be rejected.");
      browser.test.sendMessage("finished invalid image");
    }''' % PNG)
INVALID_TYPE = JS('''async function background() {
      // setImageData expects "png" or "jpeg", but we pass "image/png" here.
      browser.test.assertThrows(
        () => { browser.clipboard.setImageData(new ArrayBuffer(0), "image/png"); },
        /Type error for parameter type \\(Invalid enumeration value "image[/]png"\\)/,
        "An invalid type for setImageData should be rejected.");
      browser.test.sendMessage("finished invalid type");
    }''')


class ClipboardImageTest(FirefoxTest):

    hosts = ('mochi.test',)
    routes = {'/field': (200, {'Content-Type': 'text/html'},
                         b'<!DOCTYPE html><title>field</title><textarea autofocus></textarea>')}

    def run_background(self, background, permission, message=None):
        extension = self.load_extension(background=background,
                                        manifest={'permissions': [permission]})
        extension.startup()
        if message:
            extension.await_message(message)
        else:
            extension.await_finish()
        extension.unload()

    def reset_clipboard(self):
        page = self.open_tab(FIELD)
        page.eval('const field = document.querySelector("textarea");'
                  'field.value = "This is the default value of the clipboard in the test.";'
                  'field.focus(); field.select();'
                  'document.addEventListener("copy", () => { globalThis.copied = true; }); 0')
        self.browser.key('ctrl+c')
        wait_for(lambda: page.eval('globalThis.copied === true'), what='the text to be copied')
        self.browser.close_target(page)

    def check_copy(self, image, image_type):
        self.reset_clipboard()
        self.run_background(JS(COPY % (image, image_type)), 'clipboardWrite',
                            'Called setImageData')
        # Checks that the clipboard has the test's image.
        self.run_background(f'({CHECK_IMAGE})("{image_type}");', 'clipboardRead',
                            'tested image on clipboard')

    def test_01_without_clipboard_permission(self):
        self.run_background(NO_PERMISSION, 'clipboardRead')

    def test_02_copy_png(self):
        self.check_copy(PNG, 'png')

    def test_03_copy_jpeg(self):
        self.check_copy(JPEG, 'jpeg')

    def test_04_copy_invalid_image(self):
        self.run_background(INVALID_IMAGE, 'clipboardWrite', 'finished invalid image')

    def test_05_copy_invalid_image_type(self):
        self.run_background(INVALID_TYPE, 'clipboardWrite', 'finished invalid type')
