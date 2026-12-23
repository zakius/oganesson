"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_background_sub_windows.js.

The add-ons' code is Firefox's, as it is. moz-extension: URLs are
chrome-extension: ones here. Firefox loads the second add-on twice, from its
packed file and unpacked: DevTools and --load-extension load only a folder,
so the port has the unpacked load, the one that failed in Firefox (bug
1926106), and leaves out the packed one.
"""

from extension_test_utils import JS, FirefoxTest


class BackgroundSubWindowsTest(FirefoxTest):

    def test_01_background_window(self):
        extension = self.load_extension(background=JS('''function background() {
      browser.test.log("background script executed");

      browser.test.sendMessage("background-script-load");

      let img = document.createElement("img");
      img.src =
        "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";
      document.body.appendChild(img);

      img.onload = () => {
        browser.test.log("image loaded");

        let iframe = document.createElement("iframe");
        iframe.src = "about:blank?1";

        iframe.onload = () => {
          browser.test.log("iframe loaded");
          setTimeout(() => {
            browser.test.notifyPass("background sub-window test done");
          }, 0);
        };
        document.body.appendChild(iframe);
      };
    }'''))

        load_count = []
        extension.on_message('background-script-load', lambda: load_count.append(1))

        extension.startup()

        extension.await_finish('background sub-window test done')

        self.assertEqual(len(load_count), 1, 'background script loaded only once')

        extension.unload()

    def test_02_background_moz_ext_subframe(self):
        # Test bgpage moz-extension subframe in addon temporarily installed as unpacked
        ext_unpacked = self.load_extension(
            manifest={
                'background': {'scripts': ['bg.js']},
                'browser_specific_settings': {'gecko': {'id': 'bg-subframe@test-addon'}},
            },
            files={
                'bg.js': JS('''function () {
        const subframe = document.createElement("iframe");
        subframe.src = "iframe.html";
        subframe.onload = () =>
          browser.test.sendMessage("frame-load-result", {
            type: "load",
            url: subframe.contentWindow.location.href,
          });
        subframe.onerror = () =>
          browser.test.sendMessage("frame-load-result", {
            type: "error",
            url: subframe.contentWindow.location.href,
          });
        document.body.append(subframe);
      }'''),
                'iframe.html': '<!DOCTYPE html><html><body>subframe</body></html>',
                'extpage.html': '<!DOCTYPE html><html><body>extpage</body></html>',
            })
        ext_unpacked.startup()
        base = f'chrome-extension://{ext_unpacked.id}/'
        self.assertEqual(
            ext_unpacked.await_message('frame-load-result'),
            {'type': 'load', 'url': f'{base}iframe.html'},
            'Expect moz-extension subframe to be loaded successfully in unpacked extension')

        # Test _generated_background_page.html set as subframe url
        extpage = self.open_tab(f'{base}extpage.html')
        result = extpage.eval('''new Promise(resolve => {
      const doc = document;
      const frame = doc.createElement("iframe");
      frame.src = "_generated_background_page.html";
      frame.onload = () =>
        resolve({
          type: "load",
          url: frame.contentWindow.location.href,
        });
      frame.onerror = () =>
        resolve({
          type: "error",
          url: frame.contentWindow.location.href,
        });
      doc.body.append(frame);
    })''', gesture=False)

        self.assertEqual(
            result,
            {'type': 'load', 'url': f'{base}_generated_background_page.html'},
            'Expect _generated_background_page.html to be loaded successfully as a subframe')

        self.assertEqual(
            ext_unpacked.await_message('frame-load-result'),
            {'type': 'load', 'url': f'{base}iframe.html'},
            'Expect moz-extension subframe to be loaded successfully in '
            '_generated_background_page subframe')
        self.browser.close_target(extpage)

        ext_unpacked.unload()
