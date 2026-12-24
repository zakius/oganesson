"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_filter_urls.js.

The add-on's code is Firefox's, as it is. Firefox's addListener() throws
"Invalid url pattern: htt:/example.com/*"; Chromium's browser process refuses
the listener later, with an error of its own in the add-on's console, which
names the pattern too."""

from extension_test_utils import JS, FirefoxTest
from harness import wait_for


class WebRequestFilterUrlsTest(FirefoxTest):

    def test_01_invalid_urls_in_webRequest_filter(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['webRequest', 'https://example.com/*'],
            },
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(() => {}, {
        urls: ["htt:/example.com/*"],
        types: ["main_frame"],
      });
    }'''))
        extension.startup()
        wait_for(lambda: any("'htt:/example.com/*' is not a valid URL pattern." in line
                             for line in self.console_errors()),
                 what='the error about the pattern')
        extension.unload()
