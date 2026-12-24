"""Port of Firefox's
browser/components/extensions/test/xpcshell/test_ext_browsingData_downloads.js.

The add-on's code is Firefox's, as it is. Firefox puts canceled downloads with
dates of its choice in Gecko's lists (Downloads.sys.mjs). Here a helper
add-on, allowed in private windows, downloads files from a local server: the
two old ones, then it takes the time that the "recent since" step passes on,
then the two recent ones. That time goes to the add-on as a number: Firefox's
messages also carry a Date, which the harness's don't. A private window is
open for the whole test, so that its list of downloads stays. Chromium always
asks where to save a private download, so the port answers its save dialog."""

from extension_test_utils import JS, FirefoxTest

OLD_NAMES = ('old-public.txt', 'old-private.txt')
RECENT_NAMES = ('recent-public.txt', 'recent-private.txt')

BACKGROUND = JS(r'''function background() {
    browser.test.onMessage.addListener(async (msg, options) => {
      if (msg == "removeDownloads") {
        await browser.browsingData.removeDownloads(options);
      } else {
        await browser.browsingData.remove(options, { downloads: true });
      }
      browser.test.sendMessage("downloadsRemoved");
    });
  }''')

# Firefox's setupDownloads() and the lists' getAll(). "setup" answers with a
# time between the old downloads and the recent ones.
DOWNLOADS = JS(r'''function background() {
    const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
    async function download(url, filename) {
      let id = await browser.downloads.download({
        url,
        filename,
        incognito: filename.includes("private"),
        conflictAction: "overwrite",
      });
      if (filename.includes("private")) {
        browser.test.sendMessage("private download");
      }
      while ((await browser.downloads.search({ id }))[0].state != "complete") {
        await sleep(20);
      }
    }
    browser.test.onMessage.addListener(async (msg, url, oldNames, recentNames) => {
      if (msg == "window") {
        await browser.windows.create({ incognito: true, url: "about:blank" });
        browser.test.sendMessage("window");
      } else if (msg == "setup") {
        await browser.downloads.erase({});
        for (let name of oldNames) {
          await download(url, name);
        }
        await sleep(20);
        let reference = Date.now();
        await sleep(20);
        for (let name of recentNames) {
          await download(url, name);
        }
        browser.test.sendMessage("setup", reference);
      } else {
        let items = await browser.downloads.search({});
        browser.test.sendMessage(
          "names",
          items.map(item => item.filename.split("/").pop())
        );
      }
    });
  }''')


class BrowsingDataDownloadsTest(FirefoxTest):
    routes = {'/file.txt': (200, {'Content-Type': 'text/plain'}, b'file')}
    prefs = {'download': {'prompt_for_download': False}}

    def check_downloads(self, expect_old_exists=True, expect_recent_exists=True):
        self.downloads.send_message('names')
        names = self.downloads.await_message('names')
        for expected, group in ((expect_old_exists, OLD_NAMES),
                                (expect_recent_exists, RECENT_NAMES)):
            for name in group:
                self.is_(name in names, expected,
                         f'Download {name} {"was found" if expected else "was removed"}.')

    def setup_downloads(self):
        # The files of the last setup, which the save dialog would ask about.
        for file in (self.browser.home / 'Downloads').glob('*.txt'):
            file.unlink()
        self.downloads.send_message('setup', self.server.url('/file.txt'), OLD_NAMES, RECENT_NAMES)
        for _ in ('old', 'recent'):
            self.downloads.await_message('private download')
            self.browser.answer_save_dialog()
        reference = self.downloads.await_message('setup')
        self.check_downloads()
        return reference

    def test_01_downloads(self):
        self.downloads = self.load_extension(
            incognito_override='spanning',
            manifest={'permissions': ['downloads']},
            background=DOWNLOADS)
        self.downloads.startup()
        self.downloads.send_message('window')
        self.downloads.await_message('window')

        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'permissions': ['browsingData'],
            })

        def test_removal_method(method):
            # Clear downloads with no since value.
            self.setup_downloads()
            extension.send_message(method, {})
            extension.await_message('downloadsRemoved')
            self.check_downloads(False, False)

            # Clear downloads with recent since value.
            reference = self.setup_downloads()
            extension.send_message(method, {'since': reference})
            extension.await_message('downloadsRemoved')
            self.check_downloads(True, False)

            # Clear downloads with old since value.
            reference = self.setup_downloads()
            extension.send_message(method, {'since': reference - 100000})
            extension.await_message('downloadsRemoved')
            self.check_downloads(False, False)

        extension.startup()

        test_removal_method('removeDownloads')
        test_removal_method('remove')

        extension.unload()
        self.downloads.unload()
