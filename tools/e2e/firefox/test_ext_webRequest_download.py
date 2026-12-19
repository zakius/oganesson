"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_download.js.

The add-on's code is Firefox's, as it is. It cancels the request, so nothing
serves example.com; host_rules keeps a request that it misses off the
network."""

from extension_test_utils import JS, FirefoxTest


class WebRequestDownloadTest(FirefoxTest):
    prefs = {'download': {'prompt_for_download': False}}
    host_rules = ('MAP example.com ~NOTFOUND',)

    def test_01_testDownload(self):
        extension = self.load_extension(
            manifest={
                'permissions': [
                    'webRequest',
                    'webRequestBlocking',
                    'downloads',
                    'https://example.com/*',
                ],
            },
            background=JS(r'''async function () {
      browser.webRequest.onBeforeRequest.addListener(
        () => {
          browser.test.sendMessage("request_intercepted");
          return { cancel: true };
        },
        {
          urls: ["https://example.com/downloadtest"],
        },
        ["blocking"]
      );

      browser.downloads.onChanged.addListener(delta => {
        browser.test.assertEq(delta.state.current, "interrupted");
        browser.test.sendMessage("done");
      });

      await browser.downloads.download({
        url: "https://example.com/downloadtest",
        filename: "example.txt",
      });
    }'''))

        extension.startup()
        extension.await_message('request_intercepted')
        extension.await_message('done')
        extension.unload()
