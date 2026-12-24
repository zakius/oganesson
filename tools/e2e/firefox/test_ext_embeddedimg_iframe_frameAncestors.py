"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_embeddedimg_iframe_frameAncestors.html.

The add-on's code is Firefox's, as it is, and so are the checks of each
request, in Python."""

from extension_test_utils import JS
from firefox.head_mochitest import DIR, MochitestTest

FILE_URL = f'http://mochi.test:8888{DIR}/file_contains_iframe.html'


class EmbeddedImgIframeFrameAncestorsTest(MochitestTest):

    def test_01_frameAncestors(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['webRequest', '<all_urls>'],
            },
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        details => {
          browser.test.sendMessage("onBeforeRequest", details);
        },
        {
          urls: [
          "http://example.org/*/file_contains_img.html",
          "http://mochi.test/*/file_contains_iframe.html",
          "*://*/*.png",
          ],
        }
      );
    }'''))
        extension.startup()
        win = self.open_tab(FILE_URL)

        requests = {}
        for _ in range(3):
            details = extension.await_message('onBeforeRequest')
            requests[details['url'].rsplit('/', 1)[-1]] = details
        self.is_({name: (details['type'], len(details['frameAncestors']))
                  for name, details in requests.items()},
                 {'file_contains_iframe.html': ('main_frame', 0),
                  'file_contains_img.html': ('sub_frame', 1),
                  'file_image_good.png': ('image', 1)},
                 'the type and the number of ancestors of each request')
        frame = requests['file_contains_img.html']
        image = requests['file_image_good.png']
        for details in (frame, image):
            self.is_(details['frameAncestors'][0]['frameId'], details['parentFrameId'],
                     'frameAncestors[0] should match parentFrameId')
        self.is_(image['frameId'], frame['frameId'], 'frameId for image and iframe should match')

        self.browser.close_target(win)
        extension.unload()
