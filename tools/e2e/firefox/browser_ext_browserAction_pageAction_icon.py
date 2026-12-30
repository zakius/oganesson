"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_browserAction_pageAction_icon.js.

The add-ons' code is Firefox's, as it is. testDetailsObjects: Firefox reads
the URLs that each button's icon has for a scale of 1 and of 2. Here every
icon file is an image of one colour of its own (the .svg ones real SVG
images), and the port reads the colour that the button shows on the screen in
two browsers, one at a device scale factor of 1 and one at 2. The add-on's
ImageData icons are red or green in their top left quarter, which is where the
port reads. Four icon files that Firefox's add-on names but doesn't have are
there too: this browser's setIcon() rejects for a missing file, where Firefox
only hands on its URL.

Left out: the icon of a button before its first setIcon(),
extensionGeneric.svg, a file of Firefox's own; and image-set(), Gecko's way to
hold the two URLs.
"""

import itertools

from extension_test_utils import JS, FirefoxTest
from firefox import head
from harness import WINDOW, wait_for
from test_importer import png

RED = (255, 0, 0)
GREEN = (0, 128, 0)
# Colours that differ from each other and from the ImageData icons, none grey.
COLOURS = [colour for colour in itertools.product((0, 128, 255), repeat=3)
           if len(set(colour)) > 1 and colour not in (RED, GREEN)]
PATHS = ('/data/16.svg', '/data/18.svg', '/data/16.png', '/data/18.png', '/data/32.png',
         '/data/36.png', '/data/48.png', '/data/64.png', '/data/128.png', '/a.png', '/data/2.png',
         '/data/100.png', '/data/a.png', '/data/a-x2.png',
         # Named by Firefox's add-on, which doesn't have them.
         '/data/a-16.png', '/data/a-32.png', '/data/a-64.png', '/data/6.png')
ICONS = dict(zip(PATHS, COLOURS))


def icon_file(path, colour):
    if path.endswith('.svg'):
        size = path[len('/data/'):-len('.svg')]
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}">'
                '<rect width="100%" height="100%" fill="#{:02x}{:02x}{:02x}"/></svg>'.format(*colour))
    return png(colour)


class BrowserActionPageActionIconTest(FirefoxTest):
    scale = 1

    def shown_icon(self, button, icons):
        """The name in `icons` ({name: (r, g, b)}) of the icon that `button`
        shows, by the colour of the icon's top left quarter, five places left
        and up from the centre: nearer, at 1x, a 16px icon drawn from the 2x2
        ImageData blends its colour with the transparent pixels beside it.
        UI DevTools gives places before scaling, the screen has the scaled pixels."""
        x, y = button.center
        pixel = self.browser.pixel((x - 5) * self.scale, (y - 5) * self.scale)
        return next((name for name, colour in icons.items()
                     if all(abs(a - b) < 40 for a, b in zip(pixel, colour))), pixel)

    def assert_icon(self, get_button, icons, expected, message):
        """The button changes its icon a moment after setIcon() resolves."""
        try:
            wait_for(lambda: self.shown_icon(get_button(), icons) == expected, timeout=2,
                     what=message)
        except AssertionError:
            pass
        self.is_(self.shown_icon(get_button(), icons), expected, message)

    # Test that various combinations of icon details specs, for both paths
    # and ImageData objects, result in the correct image being displayed in
    # all display resolutions.
    def test_01_details_objects(self):
        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_area': 'navbar',
                },
                'page_action': {},
                'background': {
                    'page': 'data/background.html',
                },
            },

            files={
                'data/background.html': '<script src="background.js"></script>',
                'data/background.js': JS(r'''
  function background() {
    function getImageData(color) {
      let canvas = document.createElement("canvas");
      canvas.width = 2;
      canvas.height = 2;
      let canvasContext = canvas.getContext("2d");

      canvasContext.clearRect(0, 0, canvas.width, canvas.height);
      canvasContext.fillStyle = color;
      canvasContext.fillRect(0, 0, 1, 1);

      return {
        url: canvas.toDataURL("image/png"),
        imageData: canvasContext.getImageData(
          0,
          0,
          canvas.width,
          canvas.height
        ),
      };
    }

    let imageData = {
      red: getImageData("red"),
      green: getImageData("green"),
    };

    // eslint-disable indent, indent-legacy
    let iconDetails = [
      // Only paths.
      {
        details: { path: "a.png" },
        resolutions: {
          1: {
            browserActionImageURL: browser.runtime.getURL("data/a.png"),
            pageActionImageURL: browser.runtime.getURL("data/a.png"),
          },
          2: {
            browserActionImageURL: browser.runtime.getURL("data/a.png"),
            pageActionImageURL: browser.runtime.getURL("data/a.png"),
          },
        },
      },
      {
        details: { path: "/a.png" },
        resolutions: {
          1: {
            browserActionImageURL: browser.runtime.getURL("a.png"),
            pageActionImageURL: browser.runtime.getURL("a.png"),
          },
          2: {
            browserActionImageURL: browser.runtime.getURL("a.png"),
            pageActionImageURL: browser.runtime.getURL("a.png"),
          },
        },
      },
      {
        details: { path: { 19: "a.png" } },
        resolutions: {
          1: {
            browserActionImageURL: browser.runtime.getURL("data/a.png"),
            pageActionImageURL: browser.runtime.getURL("data/a.png"),
          },
          2: {
            browserActionImageURL: browser.runtime.getURL("data/a.png"),
            pageActionImageURL: browser.runtime.getURL("data/a.png"),
          },
        },
      },
      {
        details: { path: { 38: "a.png" } },
        resolutions: {
          1: {
            browserActionImageURL: browser.runtime.getURL("data/a.png"),
            pageActionImageURL: browser.runtime.getURL("data/a.png"),
          },
          2: {
            browserActionImageURL: browser.runtime.getURL("data/a.png"),
            pageActionImageURL: browser.runtime.getURL("data/a.png"),
          },
        },
      },
      {
        details: { path: { 19: "a.png", 38: "a-x2.png" } },
        resolutions: {
          1: {
            browserActionImageURL: browser.runtime.getURL("data/a.png"),
            pageActionImageURL: browser.runtime.getURL("data/a.png"),
          },
          2: {
            browserActionImageURL: browser.runtime.getURL("data/a-x2.png"),
            pageActionImageURL: browser.runtime.getURL("data/a-x2.png"),
          },
        },
      },
      {
        details: {
          path: { 16: "a-16.png", 32: "a-32.png", 64: "a-64.png" },
        },
        resolutions: {
          1: {
            browserActionImageURL: browser.runtime.getURL("data/a-16.png"),
            pageActionImageURL: browser.runtime.getURL("data/a-16.png"),
          },
          2: {
            browserActionImageURL: browser.runtime.getURL("data/a-32.png"),
            pageActionImageURL: browser.runtime.getURL("data/a-32.png"),
          },
        },
      },

      // Test that CSS strings are escaped properly.
      {
        details: { path: 'a.png#" \\' },
        resolutions: {
          1: {
            browserActionImageURL: browser.runtime.getURL(
              "data/a.png#%22%20%5C"
            ),
            pageActionImageURL: browser.runtime.getURL("data/a.png#%22%20%5C"),
          },
          2: {
            browserActionImageURL: browser.runtime.getURL(
              "data/a.png#%22%20%5C"
            ),
            pageActionImageURL: browser.runtime.getURL("data/a.png#%22%20%5C"),
          },
        },
      },

      // Only ImageData objects.
      {
        details: { imageData: imageData.red.imageData },
        resolutions: {
          1: {
            browserActionImageURL: imageData.red.url,
            pageActionImageURL: imageData.red.url,
          },
          2: {
            browserActionImageURL: imageData.red.url,
            pageActionImageURL: imageData.red.url,
          },
        },
      },
      {
        details: { imageData: { 19: imageData.red.imageData } },
        resolutions: {
          1: {
            browserActionImageURL: imageData.red.url,
            pageActionImageURL: imageData.red.url,
          },
          2: {
            browserActionImageURL: imageData.red.url,
            pageActionImageURL: imageData.red.url,
          },
        },
      },
      {
        details: { imageData: { 38: imageData.red.imageData } },
        resolutions: {
          1: {
            browserActionImageURL: imageData.red.url,
            pageActionImageURL: imageData.red.url,
          },
          2: {
            browserActionImageURL: imageData.red.url,
            pageActionImageURL: imageData.red.url,
          },
        },
      },
      {
        details: {
          imageData: {
            19: imageData.red.imageData,
            38: imageData.green.imageData,
          },
        },
        resolutions: {
          1: {
            browserActionImageURL: imageData.red.url,
            pageActionImageURL: imageData.red.url,
          },
          2: {
            browserActionImageURL: imageData.green.url,
            pageActionImageURL: imageData.green.url,
          },
        },
      },

      // Mixed path and imageData objects.
      //
      // The behavior is currently undefined if both |path| and
      // |imageData| specify icons of the same size.
      {
        details: {
          path: { 19: "a.png" },
          imageData: { 38: imageData.red.imageData },
        },
        resolutions: {
          1: {
            browserActionImageURL: browser.runtime.getURL("data/a.png"),
            pageActionImageURL: browser.runtime.getURL("data/a.png"),
          },
          2: {
            browserActionImageURL: imageData.red.url,
            pageActionImageURL: imageData.red.url,
          },
        },
      },
      {
        details: {
          path: { 38: "a.png" },
          imageData: { 19: imageData.red.imageData },
        },
        resolutions: {
          1: {
            browserActionImageURL: imageData.red.url,
            pageActionImageURL: imageData.red.url,
          },
          2: {
            browserActionImageURL: browser.runtime.getURL("data/a.png"),
            pageActionImageURL: browser.runtime.getURL("data/a.png"),
          },
        },
      },

      // A path or ImageData object by itself is treated as a 19px icon.
      {
        details: {
          path: "a.png",
          imageData: { 38: imageData.red.imageData },
        },
        resolutions: {
          1: {
            browserActionImageURL: browser.runtime.getURL("data/a.png"),
            pageActionImageURL: browser.runtime.getURL("data/a.png"),
          },
          2: {
            browserActionImageURL: imageData.red.url,
            pageActionImageURL: imageData.red.url,
          },
        },
      },
      {
        details: {
          path: { 38: "a.png" },
          imageData: imageData.red.imageData,
        },
        resolutions: {
          1: {
            browserActionImageURL: imageData.red.url,
            pageActionImageURL: imageData.red.url,
          },
          2: {
            browserActionImageURL: browser.runtime.getURL("data/a.png"),
            pageActionImageURL: browser.runtime.getURL("data/a.png"),
          },
        },
      },

      // Various resolutions
      {
        details: { path: { 18: "a.png", 36: "a-x2.png" } },
        resolutions: {
          1: {
            browserActionImageURL: browser.runtime.getURL("data/a.png"),
            pageActionImageURL: browser.runtime.getURL("data/a.png"),
          },
          2: {
            browserActionImageURL: browser.runtime.getURL("data/a-x2.png"),
            pageActionImageURL: browser.runtime.getURL("data/a-x2.png"),
          },
        },
      },
      {
        details: { path: { 16: "a.png", 30: "a-x2.png" } },
        resolutions: {
          1: {
            browserActionImageURL: browser.runtime.getURL("data/a.png"),
            pageActionImageURL: browser.runtime.getURL("data/a.png"),
          },
          2: {
            browserActionImageURL: browser.runtime.getURL("data/a-x2.png"),
            pageActionImageURL: browser.runtime.getURL("data/a-x2.png"),
          },
        },
      },
      {
        details: { path: { 16: "16.png", 100: "100.png" } },
        resolutions: {
          1: {
            browserActionImageURL: browser.runtime.getURL("data/16.png"),
            pageActionImageURL: browser.runtime.getURL("data/16.png"),
          },
          2: {
            browserActionImageURL: browser.runtime.getURL("data/100.png"),
            pageActionImageURL: browser.runtime.getURL("data/100.png"),
          },
        },
      },
      {
        details: { path: { 2: "2.png" } },
        resolutions: {
          1: {
            browserActionImageURL: browser.runtime.getURL("data/2.png"),
            pageActionImageURL: browser.runtime.getURL("data/2.png"),
          },
          2: {
            browserActionImageURL: browser.runtime.getURL("data/2.png"),
            pageActionImageURL: browser.runtime.getURL("data/2.png"),
          },
        },
      },
      {
        details: {
          path: {
            16: "16.svg",
            18: "18.svg",
          },
        },
        resolutions: {
          1: {
            browserActionImageURL: browser.runtime.getURL("data/16.svg"),
            pageActionImageURL: browser.runtime.getURL("data/16.svg"),
          },
          2: {
            browserActionImageURL: browser.runtime.getURL("data/18.svg"),
            pageActionImageURL: browser.runtime.getURL("data/18.svg"),
          },
        },
      },
      {
        details: {
          path: {
            6: "6.png",
            18: "18.png",
            36: "36.png",
            48: "48.png",
            128: "128.png",
          },
        },
        resolutions: {
          1: {
            browserActionImageURL: browser.runtime.getURL("data/18.png"),
            pageActionImageURL: browser.runtime.getURL("data/18.png"),
          },
          2: {
            browserActionImageURL: browser.runtime.getURL("data/36.png"),
            pageActionImageURL: browser.runtime.getURL("data/36.png"),
          },
        },
        menuResolutions: {
          1: browser.runtime.getURL("data/36.png"),
          2: browser.runtime.getURL("data/128.png"),
        },
      },
      {
        details: {
          path: {
            16: "16.png",
            18: "18.png",
            32: "32.png",
            48: "48.png",
            64: "64.png",
            128: "128.png",
          },
        },
        resolutions: {
          1: {
            browserActionImageURL: browser.runtime.getURL("data/16.png"),
            pageActionImageURL: browser.runtime.getURL("data/16.png"),
          },
          2: {
            browserActionImageURL: browser.runtime.getURL("data/32.png"),
            pageActionImageURL: browser.runtime.getURL("data/32.png"),
          },
        },
        menuResolutions: {
          1: browser.runtime.getURL("data/32.png"),
          2: browser.runtime.getURL("data/64.png"),
        },
      },
      {
        details: {
          path: {
            18: "18.png",
            32: "32.png",
            48: "48.png",
            128: "128.png",
          },
        },
        resolutions: {
          1: {
            browserActionImageURL: browser.runtime.getURL("data/32.png"),
            pageActionImageURL: browser.runtime.getURL("data/32.png"),
          },
          2: {
            browserActionImageURL: browser.runtime.getURL("data/32.png"),
            pageActionImageURL: browser.runtime.getURL("data/32.png"),
          },
        },
      },
    ];
    /* eslint-enable indent, indent-legacy */

    // Allow serializing ImageData objects for logging.
    ImageData.prototype.toJSON = () => "<ImageData>";

    let tabId;

    browser.test.onMessage.addListener((msg, test) => {
      if (msg != "setIcon") {
        browser.test.fail("expecting 'setIcon' message");
      }

      let details = iconDetails[test.index];

      let detailString = JSON.stringify(details);
      browser.test.log(
        `Setting browserAction/pageAction to ${detailString} expecting URLs ${JSON.stringify(
          details.resolutions
        )}`
      );

      Promise.all([
        browser.browserAction.setIcon(
          Object.assign({ tabId }, details.details)
        ),
        browser.pageAction.setIcon(Object.assign({ tabId }, details.details)),
      ]).then(() => {
        browser.test.sendMessage("iconSet");
      });
    });

    // Generate a list of tests and resolutions to send back to the test
    // context.
    //
    // This process is a bit convoluted, because the outer test context needs
    // to handle checking the button nodes and changing the screen resolution,
    // but it can't pass us icon definitions with ImageData objects. This
    // shouldn't be a problem, since structured clones should handle ImageData
    // objects without issue. Unfortunately, |cloneInto| implements a slightly
    // different algorithm than we use in web APIs, and does not handle them
    // correctly.
    let tests = [];
    for (let [idx, icon] of iconDetails.entries()) {
      tests.push({
        index: idx,
        menuResolutions: icon.menuResolutions,
        resolutions: icon.resolutions,
      });
    }

    // Sort by resolution, so we don't needlessly switch back and forth
    // between each test.
    tests.sort(test => test.resolution);

    browser.tabs.query({ active: true, currentWindow: true }, tabs => {
      tabId = tabs[0].id;
      browser.pageAction.show(tabId).then(() => {
        browser.test.sendMessage("ready", tests);
      });
    });
  }
'''),
                **{path[1:]: icon_file(path, colour) for path, colour in ICONS.items()},
            })

        extension.startup()

        tests = extension.await_message('ready')

        # The ImageData icons by their data: URLs: the first one is red.
        data_urls = [url for test in tests for urls in test['resolutions'].values()
                     for url in urls.values() if url.startswith('data:')]
        base = f'moz-extension://{extension.id}'
        icons = {base + path: colour for path, colour in ICONS.items()}
        icons.update({url: GREEN for url in data_urls})
        icons[data_urls[0]] = RED

        head.wait_page_action_button(self, extension)

        for test in tests:
            extension.send_message('setIcon', test)
            extension.await_message('iconSet')

            expected = test['resolutions'][str(self.scale)]
            # The file's URL without the fragment that one test has.
            self.assert_icon(lambda: head.action_button(self), icons,
                             expected['browserActionImageURL'].split('#')[0],
                             f"browserActionImageURL of test {test['index']}")
            self.assert_icon(lambda: head.page_action_button(self, extension), icons,
                             expected['pageActionImageURL'].split('#')[0],
                             f"pageActionImageURL of test {test['index']}")

        extension.unload()

    # NOTE: The current goal of this test is ensuring that Bug 1397196 has been fixed,
    # and so this test extension manifest has a browser action which specify
    # a theme based icon and a pageAction, both the pageAction and the browserAction
    # have a common default_icon.
    def test_02_page_action_icon_loading_on_browser_action_themed_icon(self):
        icons = {'common_cached_icon.png': (0, 0, 255), '1.png': RED, '2.png': GREEN}
        extension = self.load_extension(
            background=JS('''
  async function background() {
    const tabs = await browser.tabs.query({ active: true });
    await browser.pageAction.show(tabs[0].id);

    browser.test.sendMessage("ready");
  }
'''),
            manifest={
                'name': 'Foo Extension',

                'browser_action': {
                    'default_icon': 'common_cached_icon.png',
                    'default_popup': 'default_popup.html',
                    'default_title': 'BrowserAction title',
                    'default_area': 'navbar',
                    'theme_icons': [
                        {
                            'dark': '1.png',
                            'light': '2.png',
                            'size': 16,
                        },
                    ],
                },

                'page_action': {
                    'default_icon': 'common_cached_icon.png',
                    'default_popup': 'default_popup.html',
                    'default_title': 'PageAction title',
                },

                'permissions': ['tabs'],
            },

            files={
                **{name: png(colour) for name, colour in icons.items()},
                'default_popup.html': '<!DOCTYPE html><html><body>popup</body></html>',
            })

        extension.startup()

        extension.await_message('ready')

        self.assert_icon(lambda: head.wait_page_action_button(self, extension), icons,
                         'common_cached_icon.png', 'Got the expected pageAction icon url')

        extension.unload()


class BrowserActionPageActionIconHiDpiTest(BrowserActionPageActionIconTest):
    scale = 2
    # A window half as large before scaling fits the screen.
    browser_args = (*FirefoxTest.browser_args, '--force-device-scale-factor=2',
                    f'--window-size={WINDOW[0] // 2},{WINDOW[1] // 2}')
