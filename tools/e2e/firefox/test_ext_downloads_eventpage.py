"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_downloads_eventpage.js.

The add-ons' code is Firefox's, as it is. Firefox turns on its pref
extensions.eventPages.enabled; this browser runs event pages without it.
Firefox's setup task makes a download folder of its own and points its
download prefs at it; here downloads go to the Downloads folder of the
browser's own temporary HOME, without asking where (the class's prefs), and
the folder has to be empty at the end, as Firefox's cleanup checks.
createHttpServer() is the class's server, at localhost as in Firefox.

terminateBackground() is the event page stopping when idle, quick with
EVENT_PAGE_ARGS; Firefox's check that the background context is gone after
it is that wait. Firefox's restart of the add-on manager is a restart of the
browser (restart_browser()). The add-on loaded with
use_addon_manager='permanent' restarts the browser as it loads, which removes
the temporary add-ons, so it starts before the download add-on here, where
Firefox starts it after. The download add-on's event page stays up in Firefox
for the whole task, well within Gecko's idle time; here the port holds a
DevTools session on it, which keeps a Chromium event page up, so that the
download's ID stays in its page between the "download" and "erase" messages.
After the restart, Firefox's event page waits for an event; this browser
starts it as it loads the add-on, and the port awaits its "ready".

Left out: AddonTestUtils' start of Gecko's add-on manager and its
overrideCertDB(); terminateBackground()'s disableResetIdleForTest, a test-only
hook of Gecko's idle timer; and assertPersistentListeners(), which reads
Gecko's primed listeners."""

from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest

TXT_FILE = 'file_download.txt'
# Firefox's data/file_download.txt.
TXT_DATA = b'This is a sample file used in download tests.\n'


class DownloadsEventPageTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)
    prefs = {'download': {'prompt_for_download': False}}
    routes = {f'/data/{TXT_FILE}': (200, {'Content-Type': 'text/plain'}, TXT_DATA)}

    def test_01_setup(self):
        # The download folder and prefs are the class's (the docstring says
        # how).
        pass

    def test_02_downloads_event_page(self):
        txt_url = self.server.url(f'/data/{TXT_FILE}', host='localhost')

        # A simple download driving extension
        dl_extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'downloader@mochitest'}},
                'permissions': ['downloads'],
                'background': {'persistent': False},
            },
            background=JS('''function background() {
        let downloadId;
        browser.downloads.onChanged.addListener(async info => {
          if (info.state && info.state.current === "complete") {
            browser.test.sendMessage("downloadComplete");
          }
        });
        browser.test.onMessage.addListener(async (msg, opts) => {
          if (msg == "download") {
            downloadId = await browser.downloads.download(opts);
          }
          if (msg == "erase") {
            await browser.downloads.removeFile(downloadId);
            await browser.downloads.erase({ id: downloadId });
          }
        });
      }'''))

        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'permissions': ['downloads'],
                'background': {'persistent': False},
            },
            background=JS('''function background() {
        browser.downloads.onChanged.addListener(() => {
          browser.test.sendMessage("onChanged");
        });
        browser.downloads.onCreated.addListener(() => {
          browser.test.sendMessage("onCreated");
        });
        browser.downloads.onErased.addListener(() => {
          browser.test.sendMessage("onErased");
        });
        browser.test.sendMessage("ready");
      }'''))

        extension.startup()
        dl_extension.startup()
        dl_background = self.browser.extension_background(dl_extension.id)
        try:
            extension.await_message('ready')

            extension.terminate_background()

            # test download events waken background
            dl_extension.send_message('download', {
                'url': txt_url,
                'filename': TXT_FILE,
            })
            extension.await_message('ready')
            extension.await_message('onCreated')
            extension.await_message('onChanged')

            extension.terminate_background()

            dl_extension.await_message('downloadComplete')
            dl_extension.send_message('erase')
            extension.await_message('ready')
            extension.await_message('onErased')
        finally:
            dl_background.close()
        dl_extension.unload()

        # check primed listeners after startup
        self.restart_browser()
        extension.await_message('ready')

        extension.unload()

        leftover = sorted(path.name for path in (self.browser.home / 'Downloads').iterdir())
        self.is_(leftover, [], 'no leftover file in the download directory')
