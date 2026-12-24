"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_downloads_private.js.

The add-ons' code is Firefox's, as it is. Downloads go to the Downloads folder
of the browser's own temporary HOME, without asking where (the class's prefs),
for the folder of Firefox's setup task, and it has to be empty at the end, as
Firefox's cleanup checks. withHandlingUserInput() is the message reaching the
background with a user gesture. Chromium always asks where to save a private
download, so the port answers its save dialog.

Firefox's download_blob_in_perma_private_browsing runs with the pref
browser.privatebrowsing.autostart. Here that is the policy that forces private
windows (the pref incognito.mode_availability, at 2), in a browser of its own.
Its second part opens the add-on's page with a userContextId in that mode, which
only Firefox's test helper can: containers are for regular windows, here as in
Firefox. So that part runs in a browser with regular windows (test_04), where
the add-on opens the page itself with tabs.create(), for which it has the
"cookies" permission more than Firefox's."""

import json

from extension_test_utils import JS, FirefoxTest

TXT_FILE = 'file_download.txt'
# Firefox's data/file_download.txt.
TXT_DATA = b'This is a sample file used in download tests.\n'
# policy::IncognitoModeAvailability::kForced.
FORCED = 2

PB_BACKGROUND = JS(r'''async function () {
      function promiseEvent(eventTarget, accept) {
        return new Promise(resolve => {
          eventTarget.addListener(function listener(data) {
            if (accept && !accept(data)) {
              return;
            }
            eventTarget.removeListener(listener);
            resolve(data);
          });
        });
      }
      let startTestPromise = promiseEvent(browser.test.onMessage);
      let removeTestPromise = promiseEvent(
        browser.test.onMessage,
        msg => msg == "remove"
      );
      let onCreatedPromise = promiseEvent(browser.downloads.onCreated);
      let onDonePromise = promiseEvent(
        browser.downloads.onChanged,
        delta => delta.state && delta.state.current === "complete"
      );

      browser.test.sendMessage("ready");
      let { url, filename } = await startTestPromise;

      browser.test.log("Starting private download");
      let downloadId = await browser.downloads.download({
        url,
        filename,
        incognito: true,
      });
      browser.test.sendMessage("downloadId", downloadId);

      browser.test.log("Waiting for downloads.onCreated");
      let createdItem = await onCreatedPromise;

      browser.test.log("Waiting for completion notification");
      await onDonePromise;

      // test_ext_downloads_download.js already tests whether the file exists
      // in the file system. Here we will only verify that the  downloads API
      // behaves in a meaningful way.

      let [downloadItem] = await browser.downloads.search({ id: downloadId });
      browser.test.assertEq(url, createdItem.url, "onCreated url should match");
      browser.test.assertEq(url, downloadItem.url, "download url should match");
      browser.test.assertTrue(
        createdItem.incognito,
        "created download should be private"
      );
      browser.test.assertTrue(
        downloadItem.incognito,
        "stored download should be private"
      );

      await removeTestPromise;
      browser.test.log("Removing downloaded file");
      browser.test.assertTrue(downloadItem.exists, "downloaded file exists");
      await browser.downloads.removeFile(downloadId);

      // Disabled because the assertion fails - https://bugzil.la/1381031
      // let [downloadItem2] = await browser.downloads.search({id: downloadId});
      // browser.test.assertFalse(downloadItem2.exists, "file should be deleted");

      browser.test.log("Erasing private download from history");
      let erasePromise = promiseEvent(browser.downloads.onErased);
      await browser.downloads.erase({ id: downloadId });
      browser.test.assertEq(
        downloadId,
        await erasePromise,
        "onErased should be fired for the erased private download"
      );

      browser.test.notifyPass("private download test done");
    }''')

NOT_ALLOWED_BACKGROUND = JS(r'''async function () {
      browser.downloads.onCreated.addListener(() => {
        browser.test.fail("download-onCreated");
      });
      browser.downloads.onChanged.addListener(() => {
        browser.test.fail("download-onChanged");
      });
      browser.downloads.onErased.addListener(() => {
        browser.test.fail("download-onErased");
      });
      browser.test.onMessage.addListener(async (msg, data) => {
        if (msg == "download") {
          let { url, filename, downloadId } = data;
          await browser.test.assertRejects(
            browser.downloads.download({
              url,
              filename,
              incognito: true,
            }),
            /private browsing access not allowed/,
            "cannot download using incognito without permission."
          );

          let downloads = await browser.downloads.search({ id: downloadId });
          browser.test.assertEq(
            downloads.length,
            0,
            "cannot search for incognito downloads"
          );
          let erasing = await browser.downloads.erase({ id: downloadId });
          browser.test.assertEq(
            erasing.length,
            0,
            "cannot erase incognito download"
          );

          await browser.test.assertRejects(
            browser.downloads.removeFile(downloadId),
            /Invalid download id/,
            "cannot remove incognito download"
          );
          await browser.test.assertRejects(
            browser.downloads.pause(downloadId),
            /Invalid download id/,
            "cannot pause incognito download"
          );
          await browser.test.assertRejects(
            browser.downloads.resume(downloadId),
            /Invalid download id/,
            "cannot resume incognito download"
          );
          await browser.test.assertRejects(
            browser.downloads.cancel(downloadId),
            /Invalid download id/,
            "cannot cancel incognito download"
          );
          await browser.test.assertRejects(
            browser.downloads.removeFile(downloadId),
            /Invalid download id/,
            "cannot remove incognito download"
          );
          await browser.test.assertRejects(
            browser.downloads.show(downloadId),
            /Invalid download id/,
            "cannot show incognito download"
          );
          await browser.test.assertRejects(
            browser.downloads.getFileIcon(downloadId),
            /Invalid download id/,
            "cannot show incognito download"
          );
        }
        if (msg == "download.open") {
          let { downloadId } = data;
          await browser.test.assertRejects(
            browser.downloads.open(downloadId),
            /Invalid download id/,
            "cannot open incognito download"
          );
        }
        browser.test.sendMessage("continue");
      });
    }''')

# This script creates a blob:-URL and checks that the URL can be downloaded.
TEST_SCRIPT = JS(r'''async function testScript() {
    const blobUrl = URL.createObjectURL(new Blob(["data here"]));
    const downloadId = await new Promise(resolve => {
      browser.downloads.onChanged.addListener(delta => {
        browser.test.log(`downloads.onChanged = ${JSON.stringify(delta)}`);
        if (delta.state && delta.state.current !== "in_progress") {
          resolve(delta.id);
        }
      });
      browser.downloads.download({
        url: blobUrl,
        filename: "some-blob-download.txt",
      });
    });

    let [downloadItem] = await browser.downloads.search({ id: downloadId });
    browser.test.log(`Downloaded ${JSON.stringify(downloadItem)}`);
    browser.test.assertEq(downloadItem.url, blobUrl, "expected blob URL");
    // TODO bug 1653636: should be true because of perma-private browsing.
    // browser.test.assertTrue(downloadItem.incognito, "download is private");
    browser.test.assertFalse(
      downloadItem.incognito,
      "download is private [skipped - to be fixed in bug 1653636]"
    );
    browser.test.assertTrue(downloadItem.exists, "download exists");
    await browser.downloads.removeFile(downloadId);

    browser.test.sendMessage("downloadDone");
  }''')


class DownloadsPrivateBase(FirefoxTest):
    prefs = {'download': {'prompt_for_download': False}}

    def check_no_leftover_file(self):
        leftover = sorted(path.name for path in (self.browser.home / 'Downloads').iterdir())
        self.is_(leftover, [], 'no leftover file in the download directory')

    def load_blob_extension(self, *extra_permissions):
        return self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': '@private-download-ext'}},
                'permissions': ['downloads', *extra_permissions],
            },
            background=TEST_SCRIPT,
            incognito_override='spanning',
            files={
                'test_part2.html': '''
        <!DOCTYPE html><meta charset="utf-8">
        <script src="test_part2.js"></script>
      ''',
                'test_part2.js': TEST_SCRIPT,
            })


class DownloadsPrivateTest(DownloadsPrivateBase):
    routes = {f'/data/{TXT_FILE}': (200, {'Content-Type': 'text/plain'}, TXT_DATA)}

    def test_01_setup(self):
        # The download folder and prefs are the class's.
        pass

    def test_02_private_download(self):
        txt_url = self.server.url(f'/data/{TXT_FILE}', host='localhost')
        pb_extension = self.load_extension(
            background=PB_BACKGROUND,
            manifest={
                'browser_specific_settings': {'gecko': {'id': '@spanning'}},
                'permissions': ['downloads'],
            },
            incognito_override='spanning')
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': '@not_allowed'}},
                'permissions': ['downloads', 'downloads.open'],
            },
            background=NOT_ALLOWED_BACKGROUND)

        extension.startup()
        pb_extension.startup()
        pb_extension.await_message('ready')
        pb_extension.send_message({'url': txt_url, 'filename': TXT_FILE})
        download_id = pb_extension.await_message('downloadId')
        self.browser.answer_save_dialog()
        extension.send_message('download', {
            'url': txt_url,
            'filename': TXT_FILE,
            'downloadId': download_id,
        })
        extension.await_message('continue')
        background = self.browser.extension_background(extension.id)
        try:
            message = json.dumps(['download.open', {'downloadId': download_id}])
            background.eval(f'__fxtestDeliver({message})')
        finally:
            background.close()
        extension.await_message('continue')
        pb_extension.send_message('remove')

        pb_extension.await_finish('private download test done')
        pb_extension.unload()
        extension.unload()
        self.check_no_leftover_file()

    # Regression test for https://bugzilla.mozilla.org/show_bug.cgi?id=1649463
    def test_04_download_blob_in_container(self):
        pb_extension = self.load_blob_extension('cookies')
        pb_extension.startup()
        pb_extension.await_message('downloadDone')

        # Testing download of blob:-URL with different userContextId
        background = self.browser.extension_background(pb_extension.id)
        try:
            tab_id = background.eval('''browser.tabs.create({
                url: browser.runtime.getURL("test_part2.html"),
                cookieStoreId: "firefox-container-2"}).then(tab => tab.id)''')
            pb_extension.await_message('downloadDone')
            background.eval(f'browser.tabs.remove({tab_id})')
        finally:
            background.close()
        pb_extension.unload()
        self.check_no_leftover_file()


class DownloadsPermaPrivateTest(DownloadsPrivateBase):
    prefs = {**DownloadsPrivateBase.prefs, 'incognito': {'mode_availability': FORCED}}

    # Regression test for https://bugzilla.mozilla.org/show_bug.cgi?id=1649463
    def test_03_download_blob_in_perma_private_browsing(self):
        pb_extension = self.load_blob_extension()
        pb_extension.startup()
        # Testing download of blob:-URL from extension's background page
        pb_extension.await_message('downloadDone')
        pb_extension.unload()
        self.check_no_leftover_file()
