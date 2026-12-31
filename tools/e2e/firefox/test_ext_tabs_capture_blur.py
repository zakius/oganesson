"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_tabs_capture_blur.html.

The browser reads ExtensionSettings on startup. Restart with the same
add-on and page to set runtime_blocked_hosts, then restart without it.
Firefox's enterprise guards change during the test without a restart."""

from extension_test_utils import JS
from firefox.head import HttpsTest
from firefox.head_contentscript import DUMMY
from firefox.head_mochitest import DIR


class TabsCaptureBlurTest(HttpsTest):
    https_routes = {f'{DIR}/file_sample.html': DUMMY}

    def test_guarded_page(self):
        extension = self.load_extension(
            manifest={'permissions': ['<all_urls>']},
            use_addon_manager='permanent',
            background=JS('''async function () {
      async function captureSize() {
        let img = new Image();
        img.src = await browser.tabs.captureVisibleTab();
        await img.decode();
        return { width: img.width, height: img.height };
      }

      browser.test.onMessage.addListener(async expectBlurred => {
        let { width, height } = await captureSize();
        let isBlurred = width <= 300 && height <= 300;
        browser.test.assertEq(
          expectBlurred,
          isBlurred,
          `Capture of ${width}x${height} is ${expectBlurred ? "" : "not "}blurred`
        );
        browser.test.sendMessage("captured");
      });
      browser.test.sendMessage("ready");
    }'''))
        extension.startup()
        try:
            for guarded in (False, True):
                if guarded:
                    self.browser.policies = {'ExtensionSettings': {extension.id: {
                        'runtime_blocked_hosts': ['https://example.com'],
                        'runtime_allowed_hosts': [],
                    }}}
                    self.restart_browser()
                extension.await_message('ready')
                page = self.open_tab(f'https://example.com{DIR}/file_sample.html')
                extension.send_message(guarded)
                extension.await_message('captured', timeout=10)
                self.browser.close_target(page)
        finally:
            self.browser.policies = {}
            extension.unload()
            self.restart_browser()

    def test_extension_pages(self):
        victim = self.load_extension(
            files={'page.html': '<!DOCTYPE html><html><body>victim extension page</body></html>'},
            background=JS('''async function () {
      let tab = await browser.tabs.create({
        url: browser.runtime.getURL("page.html"),
        active: true,
      });
      browser.test.sendMessage("ready");
      await new Promise(resolve => browser.test.onMessage.addListener(resolve));
      await browser.tabs.remove(tab.id);
      browser.test.sendMessage("closed");
    }'''))
        victim.startup()
        victim.await_message('ready')
        extension = self.load_extension(
            manifest={'permissions': ['<all_urls>']},
            files={'page.html': '<!DOCTYPE html><html><body>own extension page</body></html>'},
            background=JS('''async function () {
      // Capture the active tab (victim extension's page) — should be blurred.
      let blurred = await browser.tabs.captureVisibleTab();
      browser.test.assertTrue(
        blurred.startsWith("data:image/png;"),
        "Other extension's page returns PNG by default (blurred)"
      );
      let blurredImg = new Image();
      blurredImg.src = blurred;
      await blurredImg.decode();
      browser.test.assertTrue(
        blurredImg.width <= 300,
        `Blurred image width ${blurredImg.width} is at most 300`
      );
      browser.test.assertTrue(
        blurredImg.height <= 300,
        `Blurred image height ${blurredImg.height} is at most 300`
      );

      // Open own page and capture — should NOT be blurred.
      let ownTab = await browser.tabs.create({
        url: browser.runtime.getURL("page.html"),
        active: true,
      });
      let unblurred = await browser.tabs.captureVisibleTab();
      browser.test.assertTrue(
        unblurred.startsWith("data:image/png;"),
        "Own extension page capture returns PNG"
      );
      let unblurredImg = new Image();
      unblurredImg.src = unblurred;
      await unblurredImg.decode();
      browser.test.assertTrue(
        unblurredImg.width > 300 || unblurredImg.height > 300,
        `Own extension page (${unblurredImg.width}x${unblurredImg.height}) is not blurred`
      );

      await browser.tabs.remove(ownTab.id);
      browser.test.sendMessage("done");
    }'''))
        extension.startup()
        extension.await_message('done', timeout=10)
        extension.unload()
        victim.send_message('cleanup')
        victim.await_message('closed')
        victim.unload()
