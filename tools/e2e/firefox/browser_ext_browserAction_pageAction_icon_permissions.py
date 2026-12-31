"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_browserAction_pageAction_icon_permissions.js.

The add-ons' code is Firefox's, as it is. testDefaultDetails: Firefox reads
the URL of each button's icon; here foo/bar.png and the other icons are
images of one colour each, and the port reads the colour of the button on the
screen (head.action_button_state()) at a device scale factor of 1.
testSecureManifestURLsDenied: Firefox's rejected startup is the browser's
refusal to load the add-on, whose text has the "strictRelativeUrl" that
Firefox logs to its console. Left out:
PromiseTestUtils.allowMatchingRejectionsGlobally(), which keeps Firefox's test
harness from failing on packaging errors.
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head
from test_importer import png

FOO_BAR = (0, 0, 255)
BAZ_QUUX = (255, 0, 0)
DEFAULT = (0, 192, 0)
SVG = (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
       b'<rect width="24" height="24" fill="#c000c0"/></svg>')


class BrowserActionPageActionIconPermissionsTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/icon.png': (200, {'Content-Type': 'image/png'}, png(FOO_BAR)),
              '/icon.svg': (200, {'Content-Type': 'image/svg+xml'}, SVG)}

    # Test that an error is thrown when providing invalid icon sizes
    def test_01_invalid_icon_sizes(self):
        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_area': 'navbar',
                },
                'page_action': {},
            },

            background=JS('''function () {
      browser.tabs.query({ active: true, currentWindow: true }, tabs => {
        let tabId = tabs[0].id;

        let promises = [];
        for (let api of ["pageAction", "browserAction"]) {
          // helper function to run setIcon and check if it fails
          let assertSetIconThrows = function (detail) {
            detail.tabId = tabId;
            browser.test.assertThrows(
              () => browser[api].setIcon(detail),
              /an unexpected .* property/,
              "setIcon with invalid icon size"
            );
          };

          let imageData = new ImageData(1, 1);

          // test invalid icon size inputs
          for (let type of ["path", "imageData"]) {
            let img = type == "imageData" ? imageData : "test.png";

            assertSetIconThrows({ [type]: { abcdef: img } });
            assertSetIconThrows({ [type]: { "48px": img } });
            assertSetIconThrows({ [type]: { 20.5: img } });
            assertSetIconThrows({ [type]: { "5.0": img } });
            assertSetIconThrows({ [type]: { "-300": img } });
            assertSetIconThrows({ [type]: { abc: img, 5: img } });
          }

          assertSetIconThrows({
            imageData: { abcdef: imageData },
            path: { 5: "test.png" },
          });
          assertSetIconThrows({
            path: { abcdef: "test.png" },
            imageData: { 5: imageData },
          });
        }

        Promise.all(promises).then(() => {
          browser.test.notifyPass("setIcon with invalid icon size");
        });
      });
    }'''))

        extension.startup()
        extension.await_finish('setIcon with invalid icon size')

        extension.unload()

    # Test that default icon details in the manifest.json file are handled
    # correctly.
    def test_02_default_details(self):
        icons = [
            'foo/bar.png',
            '/foo/bar.png',
            {'38': 'foo/bar.png'},
            {'70': 'foo/bar.png'},
            {'38': 'foo/bar.png', '70': 'baz/quux@2x.png'},
        ]

        for icon in icons:
            extension = self.load_extension(
                manifest={
                    'browser_action': {'default_icon': icon, 'default_area': 'navbar'},
                    'page_action': {'default_icon': icon},
                },

                background=JS('''function () {
        browser.tabs.query({ active: true, currentWindow: true }, tabs => {
          let tabId = tabs[0].id;

          browser.pageAction.show(tabId).then(() => {
            browser.test.sendMessage("ready");
          });
        });
      }'''),

                files={
                    'foo/bar.png': png(FOO_BAR),
                    'baz/quux.png': png(BAZ_QUUX),
                    'baz/quux@2x.png': png(BAZ_QUUX),
                })

            extension.startup()
            extension.await_message('ready')

            state = head.action_button_state(self, {'foo/bar.png': FOO_BAR,
                                                    'baz/quux@2x.png': BAZ_QUUX})
            self.is_(state['icon'], 'foo/bar.png', f'browser action image for {icon}')

            button = head.wait_page_action_button(self, extension)
            self.is_(self.browser.pixel(*button.center), FOO_BAR,
                     f'page action image for {icon}')

            extension.unload()

            self.is_(head.page_action_button(self, extension), None,
                     'pageAction image removed from document')

    # Check that attempts to load a privileged URL as an icon image fail.
    def test_03_secure_urls_denied(self):
        # Test URLs passed to setIcon.
        extension = self.load_extension(
            manifest={
                'browser_action': {'default_area': 'navbar'},
                'page_action': {},
            },

            background=JS('''function () {
      browser.tabs.query({ active: true, currentWindow: true }, tabs => {
        let tabId = tabs[0].id;

        let urls = [
          "chrome://browser/content/browser.xhtml",
          "javascript:true",
        ];

        let promises = [];
        for (let url of urls) {
          for (let api of ["pageAction", "browserAction"]) {
            promises.push(
              browser.test.assertRejects(
                browser[api].setIcon({ tabId, path: url }),
                /Illegal URL/,
                `Load of '${url}' should fail.`
              )
            );
            // Also a path that isn't chosen, as imageData has every size.
            promises.push(
              browser.test.assertRejects(
                browser[api].setIcon({
                  tabId, path: {19: url},
                  imageData: {
                    16: new ImageData(16, 16),
                    32: new ImageData(32, 32),
                    48: new ImageData(48, 48),
                  },
                }),
                /Illegal URL/,
                `Mixed icon with '${url}' should fail.`
              )
            );
          }
        }

        Promise.all(promises).then(() => {
          browser.test.notifyPass("setIcon security tests");
        });
      });
    }'''))

        extension.startup()

        extension.await_finish('setIcon security tests')
        extension.unload()

    def test_04_secure_manifest_urls_denied(self):
        # Test URLs included in the manifest.
        for url in ('chrome://browser/content/browser.xhtml', 'javascript:true'):
            for api in ('browser_action', 'page_action'):
                extension = self.load_extension(
                    manifest={
                        api: {
                            'default_icon': url,
                            'default_area': 'navbar',
                        },
                    })

                with self.assertRaisesRegex(RuntimeError, 'match the format "strictRelativeUrl"',
                                            msg=f'{api} icon url: {url}'):
                    extension.startup()

    def test_05_mixed_icons_settle(self):
        """Not Firefox's: path beside imageData, with another site's image,
        whose pixels the page can't read, and with an empty path."""
        extension = self.load_extension(
            manifest={'browser_action': {}, 'page_action': {}},
            background=JS('''async function () {
      let [{ id: tabId }] = await browser.tabs.query({ active: true, currentWindow: true });
      let pixels = new ImageData(16, 16);
      for (let api of ["pageAction", "browserAction"]) {
        await browser[api].setIcon({ tabId, path: "http://example.com/icon.png", imageData: pixels });
        await browser[api].setIcon({ tabId, path: "", imageData: { 19: pixels, 38: pixels } });
      }
      browser.test.notifyPass("mixed icons");
    }'''))
        extension.startup()
        extension.await_finish('mixed icons')
        extension.unload()

    def test_06_images_the_page_cannot_draw(self):
        """Not Firefox's: images that show in Firefox and took more here
        (zakius/dubna#490): another site's, whose pixels the page can't read,
        and one of the add-on's own that is wider than the browser takes."""
        extension = self.load_extension(
            manifest={
                'browser_action': {'default_area': 'navbar', 'default_icon': 'default.png'},
                'page_action': {'default_icon': 'default.png'},
            },
            files={'default.png': png(DEFAULT), 'large.png': png(BAZ_QUUX, 512)},
            background=JS('''async function () {
      let [{ id: tabId }] = await browser.tabs.query({ active: true, currentWindow: true });
      await browser.pageAction.show(tabId);
      browser.test.onMessage.addListener(async path => {
        for (let api of ["pageAction", "browserAction"]) {
          await browser[api].setIcon({ tabId, path });
        }
        browser.test.sendMessage("set");
      });
      for (let api of ["pageAction", "browserAction"]) {
        await browser.test.assertRejects(
          browser[api].setIcon({ tabId, path: "http://example.com/none.png" }),
          /Could not load action icon/,
          `${api}: another site's missing image`
        );
      }
      browser.test.sendMessage("ready");
    }'''))
        extension.startup()
        extension.await_message('ready')

        colours = {'default': DEFAULT, 'other site': FOO_BAR, 'large': BAZ_QUUX,
                   'svg': (192, 0, 192)}
        icon = 'http://example.com/icon.png'
        for path, expected in ((icon, 'other site'), ('large.png', 'large'),
                               ({'38': icon}, 'other site'), ({'512': 'large.png'}, 'large'),
                               ({'16': icon, '32': icon}, 'other site'),
                               ('http://example.com/icon.svg', 'svg')):
            extension.send_message(path)
            extension.await_message('set')
            self.is_(head.action_button_state(self, colours)['icon'], expected,
                     f'browser action image for {path}')
            button = head.wait_page_action_button(self, extension)
            self.is_(self.browser.pixel(*button.center), colours[expected],
                     f'page action image for {path}')

        extension.unload()

    def test_07_no_api_that_returns_the_pixels(self):
        """Not Firefox's: declarativeContent.SetIcon and
        omnibox.sendSuggestions() make their icons with setIcon()'s code and
        give the extension the pixels, so an add-on that had either could read
        another site's image."""
        extension = self.load_extension(
            manifest={'permissions': ['declarativeContent'],
                      'omnibox': {'keyword': 'icons'}, 'browser_action': {}},
            background=JS('''function () {
      browser.test.assertEq(undefined, chrome.declarativeContent, "no declarativeContent");
      browser.test.assertEq("object", typeof browser.omnibox, "has omnibox");
      browser.test.assertEq(undefined, chrome.omnibox.sendSuggestions, "no sendSuggestions()");
      browser.test.notifyPass("no pixels");
    }'''))
        extension.startup()
        extension.await_finish('no pixels')
        extension.unload()
