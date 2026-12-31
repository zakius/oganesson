"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_contentscript_canvas.html.

The two content scripts run on the same page. Read both replies even
when the privileged one reports an error. Left out Gecko's deprecation
warning for drawWindow in the browser console."""

import base64

from extension_test_utils import JS
from firefox.head_contentscript import html
from firefox.head_mochitest import DIR, MochitestTest

IMAGE = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAAABGdBTUEAAK/INwWK6QAAABl0RVh0U29mdHdhcmUAQW'
    'RvYmUgSW1hZ2VSZWFkeXHJZTwAAAHWSURBVHjaYvz//z8DJQAggJiQOe/fv2fv7Oz8rays/N+VkfG/iYnJfyD/1+rV'
    'q7ffu3dPFpsBAAHEAHIBCJ85c8bN2Nj4vwsDw/8zQLwKiO8CcRoQu0DxqlWrdsHUwzBAAIGJmTNnPgYa9j8UqhFElw'
    'Pxf2MIDeIrKSn9FwSJoRkAEEAM0DD4DzMAyPi/G+QKY4hh5WAXGf8PDQ0FGwJ22d27CjADAAIIrLmjo+MXA9R2kAHv'
    'GBA2wwx6B8W7od6CeQcggKCmCEL8bgwxYCbUIGTDVkHDBia+CuotgACCueD3TDQN75D4xmAvCoK9ARMHBzAw0AECiB'
    'HkAlC0Mdy7x9ABNA3obAZXIAa6iKEcGlMVQHwWyjYuL2d4v2cPg8vZswx7gHyAAAK7AOif7SAbOqCmn4Ha3AHFsIDt'
    'gPq/vLz8P4MSkJ2W9h8ggBjevXvHDo4FQUQg/kdypqCg4H8lUIACnQ/SOBMYI8bAsAJFPcj1AAEEjwVQqLpAbXmH5B'
    'JjqI0gi9DTAAgDBBCcAVLkgmQ7yKCZxpCQxqUZhAECCJ4XgMl493ug21ZD+aDAXH0WLM4A9MZPXJkJIIAwTAR5pQMa'
    'laCABQUULttBGCCAGCnNzgABBgAMJ5THwGvJLAAAAABJRU5ErkJggg==')


class ContentScriptCanvasTest(MochitestTest):
    routes = {
        f'{DIR}/file_to_drawWindow.html': html('<!doctype html><body style="background: #ff9">&nbsp;'),
        f'{DIR}/file_image_good.png': (200, {'Content-Type': 'image/png'}, IMAGE),
    }

    def run_scripts(self, script):
        manifest = {'content_scripts': [{'matches': ['https://example.org/*'], 'js': ['content_script.js']}]}
        files = {'content_script.js': JS(script)}
        first = self.load_extension(manifest={**manifest, 'permissions': ['<all_urls>']}, files=files)
        second = self.load_extension(manifest=manifest, files=files)
        first.startup()
        second.startup()
        page = self.open_tab(f'https://example.org{DIR}/file_to_drawWindow.html')
        self.wait_reports(lambda: first.messages and second.messages, 'both canvas results')
        success, value = first.messages.pop(0)
        error, message = second.messages.pop(0)
        self.browser.close_target(page)
        first.unload()
        second.unload()
        self.assertEqual(error, 'error')
        self.assertEqual(success, 'success', f'Canvas with <all_urls>: {value}')
        return value, message

    def test_draw_window(self):
        colour, error = self.run_scripts('''() => {
      const canvas = document.createElement("canvas");
      const ctx = canvas.getContext("2d");
      try {
        ctx.drawWindow(window, 0, 0, 10, 10, "red");
        const {data} = ctx.getImageData(0, 0, 10, 10);
        browser.test.sendMessage("success", data.slice(0, 3).join());
      } catch (e) {
        browser.test.sendMessage("error", e.message);
      }
    }''')
        self.assertEqual(colour, '255,255,153')
        self.assertEqual(error, 'ctx.drawWindow is not a function')

    def test_tainted_canvas(self):
        result, error = self.run_scripts('''() => {
      const canvas = document.createElement("canvas");
      const ctx = canvas.getContext("2d");
      const img = new Image();

      img.onload = function() {
        ctx.drawImage(img, 0, 0);
        try {
          const png = canvas.toDataURL();
          const {data} = ctx.getImageData(0, 0, 10, 10);
          browser.test.sendMessage("success", {png, colour: data.slice(0, 4).join()});
        } catch (e) {
          browser.test.log(`Exception: ${e.message}`);
          browser.test.sendMessage("error", e.message);
        }
      };

      // Cross-origin image from example.com.
      img.src = "https://example.com/tests/toolkit/components/extensions/test/mochitest/file_image_good.png";
    }''')
        self.assertIn('tainted canvases may not be exported', error.lower())
        self.assertTrue(result['png'].startswith('data:image/png;base64,'))
        self.assertEqual(result['colour'], '0,0,0,0')
