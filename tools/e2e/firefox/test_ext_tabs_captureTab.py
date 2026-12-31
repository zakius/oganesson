"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_tabs_captureTab.html.

The add-ons' code is Firefox's, as it is, without its branches for Android.
AppTestDelegate's tabs are the harness's (open_tab()), and its click on the
browser action is a real click on the toolbar button.

test_with_all_urls_permission_mv3 captures the active tab, which is the
mochitest page itself in Firefox; here it is a tab at file_green.html.

Left out: test_without_all_urls_permission_mv3_not_granted, which turns
Firefox's preference extensions.originControls.grantByDefault off."""

import json
import urllib.parse

from extension_test_utils import JS, FirefoxTest
from firefox import head

DIR = '/tests/toolkit/components/extensions/test/mochitest/'
HTML = {'Content-Type': 'text/html'}
ROUTES = {
    f'{DIR}file_green.html': (200, HTML, b'''<meta charset=utf-8>
<title>Super green test page</title>
<body style="background: #0f0">
'''),
    f'{DIR}file_green_blue.html': (200, HTML, b'''<meta charset=utf-8>
<title>Upper square green, rest blue</title>
<style>
  div {
    position: absolute;
    width: 50vw;
    height: 50vh;
    top: 0;
    left: 0;
    background-color: lime;
  }
  :root {
    background-color: blue;
  }
</style>
<div></div>
'''),
}

CAPTURE = '''async function background({ coords, rect, scale, method, fullZoom }) {
    try {
      // Wait for the page to load
      await new Promise(resolve => {
        browser.webNavigation.onCompleted.addListener(
          () => resolve(),
          {url: [{schemes: ["data"]}]});
      });

      let [tab] = await browser.tabs.query({
        currentWindow: true,
        active: true,
      });

      // TODO: Bug 1665429 - on mobile we ignore zoom for now
      if (browser.tabs.setZoom) {
        await browser.tabs.setZoom(tab.id, fullZoom ?? 1);
      }

      let id = method === "captureVisibleTab" ? tab.windowId : tab.id;

      let [jpeg, png, ...pngs] = await Promise.all([
        browser.tabs[method](id, { format: "jpeg", quality: 95, rect, scale }),
        browser.tabs[method](id, { format: "png", quality: 95, rect, scale }),
        browser.tabs[method](id, { quality: 95, rect, scale }),
        browser.tabs[method](id, { rect, scale }),
      ]);

      if (!tab.width) {
        // We query the tab as soon as webNavigation.onCompleted is fired, but
        // that does not guarantee that the tab dimensions are available.
        // The tabs.captureVisibleTab and tabs.capture methods flush layout as
        // needed, after which dimensions are expected to be available.
        tab = await browser.tabs.get(tab.id);
        browser.test.assertTrue(tab.width > 0, `Tab has dimensions`);
      }

      browser.test.assertTrue(
        pngs.every(url => url == png),
        "All PNGs are identical"
      );

      browser.test.assertTrue(
        jpeg.startsWith("data:image/jpeg;base64,"),
        "jpeg is JPEG"
      );
      browser.test.assertTrue(
        png.startsWith("data:image/png;base64,"),
        "png is PNG"
      );

      let promises = [jpeg, png].map(
        url =>
          new Promise(resolve => {
            let img = new Image();
            img.src = url;
            img.onload = () => resolve(img);
          })
      );

      let width = (rect?.width ?? tab.width) * (scale ?? devicePixelRatio);
      let height = (rect?.height ?? tab.height) * (scale ?? devicePixelRatio);

      [jpeg, png] = await Promise.all(promises);
      let images = { jpeg, png };
      for (let format of Object.keys(images)) {
        let img = images[format];

        // WGP.drawSnapshot() deals in int coordinates, and rounds down.
        browser.test.assertTrue(
          Math.abs(width - img.width) <= 1,
          `${format} ok image width: ${img.width}, expected: ${width}`
        );
        browser.test.assertTrue(
          Math.abs(height - img.height) <= 1,
          `${format} ok image height ${img.height}, expected: ${height}`
        );

        let canvas = document.createElement("canvas");
        canvas.width = img.width;
        canvas.height = img.height;
        canvas.mozOpaque = true;

        let ctx = canvas.getContext("2d");
        ctx.drawImage(img, 0, 0);

        for (let { x, y, color } of coords) {
          x = (x + img.width) % img.width;
          y = (y + img.height) % img.height;
          let imageData = ctx.getImageData(x, y, 1, 1).data;

          if (format == "png") {
            browser.test.assertEq(
              `rgba(${color},255)`,
              `rgba(${[...imageData]})`,
              `${format} image color is correct at (${x}, ${y})`
            );
          } else {
            // Allow for some deviation in JPEG version due to lossy compression.
            const SLOP = 3;

            browser.test.log(
              `Testing ${format} image color at (${x}, ${y}), have rgba(${[
                ...imageData,
              ]}), expecting approx. rgba(${color},255)`
            );

            browser.test.assertTrue(
              Math.abs(color[0] - imageData[0]) <= SLOP,
              `${format} image color.red is correct at (${x}, ${y})`
            );
            browser.test.assertTrue(
              Math.abs(color[1] - imageData[1]) <= SLOP,
              `${format} image color.green is correct at (${x}, ${y})`
            );
            browser.test.assertTrue(
              Math.abs(color[2] - imageData[2]) <= SLOP,
              `${format} image color.blue is correct at (${x}, ${y})`
            );
            browser.test.assertEq(
              255,
              imageData[3],
              `${format} image color.alpha is correct at (${x}, ${y})`
            );
          }
        }
      }

      browser.test.notifyPass("captureTab");
    } catch (e) {
      browser.test.fail(`Error: ${e} :: ${e.stack}`);
      browser.test.notifyFail("captureTab");
    }
  }'''

TALL_DOC = '''<!DOCTYPE html>
  <meta charset=utf-8>
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <div style="background: yellow; width: 50%; height: 500px;"></div>
  <div id=scroll style="background: red; width: 25%; height: 5000px;"></div>
  Opened with the #scroll fragment, scrolls the div ^ into view.
'''

HELLO = '''
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8">
      <meta name="viewport" content="width=device-width, initial-scale=1">
    </head>
    <body><h1>hello</h1></body>
    </html>
  '''


class TabsCaptureTabTest(FirefoxTest):
    hosts = ('mochi.test', 'example.net')
    routes = ROUTES
    # The server counts as one on the internet: Chromium keeps a data: page, and
    # so the frames of test_04 and test_05, from the servers on this computer.
    browser_args = (*FirefoxTest.browser_args, '--ip-address-space-overrides=127.0.0.1:0=public')

    def open_html(self, html):
        """A foreground tab at a data: URL of `html`, at its #scroll."""
        return self.open_tab(f'data:text/html,{urllib.parse.quote(html, safe="")}#scroll')

    def run_capture(self, html, coords, **options):
        for method in ('captureTab', 'captureVisibleTab'):
            with self.subTest(method=method, **options):
                extension = self.load_extension(
                    manifest={'permissions': ['<all_urls>', 'webNavigation']},
                    background=JS(CAPTURE, json.dumps(
                        {'coords': coords, 'method': method, **options})))
                extension.startup()
                tab = self.open_html(html)
                extension.await_finish('captureTab')
                self.browser.close_target(tab)
                extension.unload()

    def edge_to_edge(self, color, full_zoom):
        neutral = [0xaa, 0xaa, 0xaa]
        html = f'''
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8">
      <meta name="viewport" content="width=device-width, initial-scale=1">
    </head>
    <body style="background-color: rgb({','.join(map(str, color))})">
      <!-- Fill most of the image with a neutral color to test edge-to-edge scaling. -->
      <div style="position: absolute;
                  left: 2px;
                  right: 2px;
                  top: 2px;
                  bottom: 2px;
                  background: rgb({','.join(map(str, neutral))});"></div>
    </body>
    </html>
  '''
        # Check the colors of the first and last pixels of the image, to make
        # sure we capture the entire frame, and scale it correctly.
        self.run_capture(html, [
            {'x': 0, 'y': 0, 'color': color},
            {'x': -1, 'y': -1, 'color': color},
            {'x': 300, 'y': 200, 'color': neutral},
        ], fullZoom=full_zoom)

    def test_01_capture_edge_to_edge(self):
        self.edge_to_edge([0, 0, 0], 1)
        self.edge_to_edge([0, 0, 0], 2)
        self.edge_to_edge([0, 0, 0], 0.5)
        self.edge_to_edge([255, 255, 255], 1)

    def test_02_scrolled_viewport(self):
        # Test currently visible viewport is captured if scrolling is involved.
        self.run_capture(TALL_DOC, [
            {'x': 50, 'y': 50, 'color': [255, 0, 0]},
            {'x': 50, 'y': -50, 'color': [255, 0, 0]},
            {'x': -50, 'y': -50, 'color': [255, 255, 255]},
        ])

    def test_03_rect_and_scale(self):
        self.run_capture(TALL_DOC, [
            {'x': 0, 'y': 0, 'color': [255, 255, 0]},
            {'x': -1, 'y': 0, 'color': [255, 255, 0]},
            {'x': 0, 'y': -1, 'color': [255, 0, 0]},
            {'x': -1, 'y': -1, 'color': [255, 0, 0]},
        ], rect={'x': 50, 'y': 50, 'width': 10, 'height': 1000}, scale=4)

    def test_04_oop_iframe(self):
        self.run_capture(f'''<!DOCTYPE html>
      <meta charset=utf-8>
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <iframe src="http://example.net{DIR}file_green.html"></iframe>
    ''', [
            {'x': 50, 'y': 50, 'color': [0, 255, 0]},
            {'x': 50, 'y': -50, 'color': [255, 255, 255]},
            {'x': -50, 'y': 50, 'color': [255, 255, 255]},
        ])

    def test_05_oop_iframe_scale(self):
        scale = 2
        self.run_capture(f'''<!DOCTYPE html>
      <meta charset=utf-8>
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <style>
        body {{
          background: yellow;
          margin: 0;
        }}
      </style>
      <iframe frameborder="0" style="width: 300px; height: 300px" src="http://example.net{DIR}file_green_blue.html"></iframe>
    ''', [
            {'x': 20 * scale, 'y': 20 * scale, 'color': [0, 255, 0]},
            {'x': 200 * scale, 'y': 20 * scale, 'color': [0, 0, 255]},
            {'x': 20 * scale, 'y': 200 * scale, 'color': [0, 0, 255]},
        ], scale=scale)

    def without_all_urls_permission(self, manifest):
        extension = self.load_extension(
            manifest={'permissions': ['tabs'], **manifest},
            background=JS('''function background() {
      browser.test.assertEq(
        undefined,
        browser.tabs.captureTab,
        'Extension without "<all_urls>" permission should not have access to captureTab'
      );
      browser.test.assertEq(
        undefined,
        browser.tabs.captureVisibleTab,
        'Extension without "<all_urls>" permission should not have access to captureVisibleTab'
      );
      browser.test.notifyPass("withoutPermissions");
    }'''))
        extension.startup()
        extension.await_finish('withoutPermissions')
        extension.unload()

    def test_06_without_all_urls_permission_mv2(self):
        self.without_all_urls_permission({'manifest_version': 2})

    def test_07_without_all_urls_permission_mv3(self):
        self.without_all_urls_permission({'manifest_version': 3})

    def test_08_with_all_urls_permission_mv3(self):
        tab = self.open_tab(f'http://mochi.test:8888{DIR}file_green.html')
        extension = self.load_extension(
            manifest={'manifest_version': 3, 'host_permissions': ['<all_urls>'],
                      'permissions': ['tabs']},
            background=JS('''async function background() {
      // captureTab and captureVisibleTab default to the current window's tab
      // when tabId / windowId are not explicitly specified, which is expected
      // to be this test's tab.
      let dataUrl = await browser.tabs.captureVisibleTab();
      browser.test.assertTrue(
        dataUrl.startsWith("data:"),
        "Got data:-URL from tabs.captureVisibleTab"
      );

      dataUrl = await browser.tabs.captureTab();
      browser.test.assertTrue(
        dataUrl.startsWith("data:"),
        "Got data:-URL from tabs.captureTab"
      );
      browser.test.notifyPass("withPermissions");
    }'''))
        extension.startup()
        extension.await_finish('withPermissions')
        extension.unload()
        self.browser.close_target(tab)

    def test_09_capture_visible_tab_with_active_tab(self):
        extension = self.load_extension(
            manifest={'browser_action': {'default_area': 'navbar'},
                      'permissions': ['webNavigation', 'tabs', 'activeTab']},
            background=JS('''async function background() {
      // Wait for the page (in the test window) to load.
      await new Promise(resolve => {
        browser.webNavigation.onCompleted.addListener(
        () => resolve(),
        {url: [{schemes: ["data"]}]});
      });

      browser.browserAction.onClicked.addListener(async tab => {
        await browser.tabs.captureVisibleTab(tab.windowId);
        browser.test.notifyPass("captureVisibleTabPermissions");
      });

      browser.test.sendMessage("ready");
    }'''))
        extension.startup()
        tab = self.open_html(HELLO)
        extension.await_message('ready')
        self.browser.click_view(head.action_button(self))
        extension.await_finish('captureVisibleTabPermissions')
        self.browser.close_target(tab)
        extension.unload()

    def test_10_capture_visible_tab_with_active_tab_and_not_user_interaction(self):
        extension = self.load_extension(
            manifest={'permissions': ['webNavigation', 'tabs', 'activeTab']},
            background=JS('''async function background() {
      // Wait for the page (in the test window) to load.
      await new Promise(resolve => {
        browser.webNavigation.onCompleted.addListener(
        () => resolve(),
        {url: [{schemes: ["data"]}]});
      });

      let [tab] = await browser.tabs.query({ currentWindow: true, active: true });
      await browser.test.assertRejects(
        browser.tabs.captureVisibleTab(tab.windowId),
        /Missing activeTab permission/,
        "Expected rejection because activeTab permission isn't set"
      );

      browser.test.notifyPass("captureVisibleTabPermissions");
    }'''))
        extension.startup()
        tab = self.open_html(HELLO)
        extension.await_finish('captureVisibleTabPermissions')
        self.browser.close_target(tab)
        extension.unload()

    def test_11_capture_visible_tab_with_active_tab_and_all_urls(self):
        extension = self.load_extension(
            manifest={'permissions': ['webNavigation', 'tabs', 'activeTab', '<all_urls>']},
            background=JS('''async function background() {
      // Wait for the page (in the test window) to load.
      await new Promise(resolve => {
        browser.webNavigation.onCompleted.addListener(
        () => resolve(),
        {url: [{schemes: ["data"]}]});
      });

      let [tab] = await browser.tabs.query({ currentWindow: true, active: true });
      await browser.tabs.captureVisibleTab(tab.windowId);

      browser.test.notifyPass("captureVisibleTabPermissions");
    }'''))
        extension.startup()
        tab = self.open_html(HELLO)
        extension.await_finish('captureVisibleTabPermissions')
        self.browser.close_target(tab)
        extension.unload()

    def test_12_capture_tab_inactive_tab(self):
        extension = self.load_extension(
            manifest={'permissions': ['tabs', 'activeTab', '<all_urls>']},
            background=JS('''async function background() {
      const tab = await browser.tabs.create({
        url: "about:blank",
        active: false,
      });

      let captureTabPromise = browser.tabs.captureTab(tab.id);
      browser.test.assertTrue(
        await captureTabPromise,
        "Got result from captureTab for background tab"
      );

      await browser.tabs.remove(tab.id);

      browser.test.sendMessage("done");
    }'''))
        extension.startup()
        extension.await_message('done')
        extension.unload()

    def test_13_capture_tab_discarded_tab(self):
        extension = self.load_extension(
            manifest={'permissions': ['tabs', 'activeTab', '<all_urls>']},
            background=JS('''async function background() {
      const tab = await browser.tabs.create({
        url: "https://example.com/?immediately_discarded",
        discarded: true,
      });

      // Log message here is to help with discovering if it gets stuck.
      browser.test.log("Calling captureTab and expecting it to reject");
      await browser.test.assertRejects(
        browser.tabs.captureTab(tab.id),
        "Cannot capture invisible tab",
        "captureTab should reject tab that starts out as discarded"
      );

      await browser.test.assertRejects(
        browser.tabs.captureTab(tab.id),
        "Cannot capture invisible tab",
        "captureTab should reject tab that is still discarded, again"
      );

      await browser.tabs.remove(tab.id);

      browser.test.sendMessage("done");
    }'''))
        extension.startup()
        extension.await_message('done')
        extension.unload()
