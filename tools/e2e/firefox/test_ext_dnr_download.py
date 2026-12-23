"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_dnr_download.js.

The add-ons' code is Firefox's, as it is. createHttpServer() is the class's
server. The files go to the test browser's own download folder.
"""

from extension_test_utils import JS, FirefoxTest


class DnrDownloadTest(FirefoxTest):
    prefs = {'download': {'prompt_for_download': False}}
    hosts = ('example.com',)
    routes = {'/downloadtest': (200, {}, b'')}

    def setUp(self):
        super().setUp()
        self.server.requests.clear()

    # Test for Bug 1579911: Check that download requests created by the
    # downloads.download API can be observed by extensions.
    # The webRequest version is in test_ext_webRequest_download.js.
    def test_01_download_api_can_be_blocked_by_dnr(self):
        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
                'permissions': ['declarativeNetRequest', 'downloads'],
                # No host_permissions here because neither the downloads nor the DNR API
                # require host permissions to download and/or block the request.
            },
            background=JS('''async function () {
      await browser.declarativeNetRequest.updateSessionRules({
        addRules: [
          {
            id: 1,
            condition: { urlFilter: "|http://example.com/downloadtest" },
            action: { type: "block" },
          },
        ],
      });

      browser.downloads.onChanged.addListener(delta => {
        browser.test.assertEq(delta.state.current, "interrupted");
        browser.test.sendMessage("done");
      });

      await browser.downloads.download({
        url: "http://example.com/downloadtest",
        filename: "example.txt",
      });
    }'''))

        extension.startup()
        extension.await_message('done')
        extension.unload()

        self.is_(self.server.requests.count('/downloadtest'), 0, 'Did not expect any download requests')

    # This tests verifies which domainType is expected to be set on requests
    # triggered by an extension through the downloads API.
    def test_02_download_api_requests_domainType(self):
        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
                'permissions': ['declarativeNetRequest', 'downloads'],
            },
            background=JS('''async function () {
      await browser.declarativeNetRequest.updateSessionRules({
        addRules: [
          {
            id: 1,
            condition: {
              urlFilter: "|http://example.com/downloadtest",
              domainType: "thirdParty",
            },
            action: { type: "block" },
          },
        ],
      });
      browser.downloads.onChanged.addListener(delta => {
        browser.test.assertEq(delta.state.current, "interrupted");
        browser.test.sendMessage("download:done");
      });

      await browser.downloads.download({
        url: "http://example.com/downloadtest",
        filename: "example.txt",
      });
    }'''))

        extension.startup()
        extension.await_message('download:done')
        extension.unload()
        self.is_(self.server.requests.count('/downloadtest'), 0, 'Did not expect any download requests')

    def test_03_download_api_ignores_dnr_from_other_extension(self):
        extension = self.load_extension(
            manifest={'manifest_version': 3, 'permissions': ['declarativeNetRequest']},
            background=JS('''async function () {
      await browser.declarativeNetRequest.updateSessionRules({
        addRules: [
          {
            id: 1,
            condition: { urlFilter: "|http://example.com/downloadtest" },
            action: { type: "block" },
          },
        ],
      });

      browser.test.sendMessage("dnr_registered");
    }'''))

        other_extension = self.load_extension(
            manifest={'permissions': ['downloads']},
            background=JS('''async function () {
      let downloadDonePromise = new Promise(resolve => {
        browser.downloads.onChanged.addListener(delta => {
          if (delta.state.current === "interrupted") {
            browser.test.fail("Download was unexpectedly interrupted");
            browser.test.notifyFail("done");
          } else if (delta.state.current === "complete") {
            resolve();
          }
        });
      });

      // This download should not have been interrupted by the other extension,
      // because declarativeNetRequest cannot match requests from other
      // extensions.
      let downloadId = await browser.downloads.download({
        url: "http://example.com/downloadtest",
        filename: "example_from_other_ext.txt",
      });
      await downloadDonePromise;
      browser.test.log("Download completed, removing file...");
      // TODO bug 1654819: On Windows the file may be recreated.
      await browser.downloads.removeFile(downloadId);
      browser.test.notifyPass("done");
    }'''))

        extension.startup()
        extension.await_message('dnr_registered')

        other_extension.startup()
        other_extension.await_finish('done')
        other_extension.unload()
        extension.unload()

        self.is_(self.server.requests.count('/downloadtest'), 1, 'Expected one download request')
