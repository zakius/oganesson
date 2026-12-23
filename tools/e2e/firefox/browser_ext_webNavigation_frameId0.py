"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_webNavigation_frameId0.js.

The add-on's code is Firefox's, as it is."""

import json

from extension_test_utils import JS, FirefoxTest
from firefox import head

DUMMY_URL = f'{head.BASE}file_dummy.html'


class WebNavigationFrameId0Test(FirefoxTest):
    hosts = ('mochi.test',)
    routes = {
        f'{head.DIR}file_dummy.html': (200, {'Content-Type': 'text/html'}, head.FILE_DUMMY_HTML),
    }

    def test_01_webNavigation_getFrameId_of_existing_main_frame(self):
        tab = self.open_tab(DUMMY_URL)

        extension = self.load_extension(
            manifest={
                'permissions': ['webNavigation'],
            },
            background=JS('''async function background(DUMMY_URL) {
    let tabs = await browser.tabs.query({ active: true, currentWindow: true });
    let frames = await browser.webNavigation.getAllFrames({
      tabId: tabs[0].id,
    });
    browser.test.assertEq(1, frames.length, "The dummy page has one frame");
    browser.test.assertEq(0, frames[0].frameId, "Main frame's ID must be 0");
    browser.test.assertEq(
      DUMMY_URL,
      frames[0].url,
      "Main frame URL must match"
    );
    browser.test.notifyPass("frameId checked");
  }''', json.dumps(DUMMY_URL)))

        extension.startup()
        extension.await_finish('frameId checked')
        extension.unload()

        self.browser.close_target(tab)
