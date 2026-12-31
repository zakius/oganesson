"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_webrtc.js.

Use a fake microphone and a grant in the test profile. Keep the same URL
in the last popup and background. Chromium's refusal is Permission denied."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_browserAction import close_browser_action


class WebRTCTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, '--use-fake-device-for-media-stream')

    def grant(self, extension):
        # Closing the DevTools session also revokes its grants.
        page = self.browser.extension_background(extension.id)
        self.addCleanup(page.close)
        page.call('Browser.setPermission', permission={'name': 'microphone'},
                  setting='granted', origin=f'chrome-extension://{extension.id}')

    def test_background_request(self):
        extension = self.load_extension(background=JS('''async function () {
      browser.test.onMessage.addListener(async msg => {
        if (msg.type != "testGUM") {
          browser.test.fail("unknown message");
        }

        await browser.test.assertRejects(
          navigator.mediaDevices.getUserMedia({ audio: true }),
          /Permission denied/,
          "Calling gUM in background pages throws an error"
        );
        browser.test.notifyPass("done");
      });
    }'''))
        extension.startup()
        self.grant(extension)
        extension.send_message({'type': 'testGUM'})
        extension.await_finish('done')
        extension.unload()

    def popup(self, name, script, granted):
        page = f'{name}.html'
        manifest = {'browser_action': {'default_popup': page, 'browser_style': True}}
        if granted:
            manifest['background'] = {'page': page}
        extension = self.load_extension(manifest=manifest, files={
            page: f'<html><head><meta charset="utf-8"><script src="{name}.js"></script></head>'
                  f'<body>{name}.js</body></html>',
            f'{name}.js': JS(script),
        })
        extension.startup()
        if granted:
            self.grant(extension)
        self.browser.click_view(self.browser.toolbar_button(extension.id))
        extension.await_finish('done', timeout=10)
        close_browser_action(self, extension)
        extension.unload()

    def test_popup_without_permission(self):
        self.popup('popup', '''function () {
        browser.test
          .assertRejects(
            navigator.mediaDevices.getUserMedia({ audio: true }),
            /Permission denied/,
            "Calling gUM in popup pages without permission throws an error"
          )
          .then(function () {
            browser.test.notifyPass("done");
          });
      }''', False)

    def test_popup_with_permission(self):
        self.popup('page', '''async function () {
        const isBackgroundPage =
          window == (await browser.runtime.getBackgroundPage());

        if (isBackgroundPage) {
          await browser.test.assertRejects(
            navigator.mediaDevices.getUserMedia({ audio: true }),
            /Permission denied/,
            "Calling gUM in background pages throws an error"
          );
        } else {
          try {
            await navigator.mediaDevices.getUserMedia({ audio: true });
            browser.test.notifyPass("done");
          } catch (err) {
            browser.test.fail(`Failed with error ${err.message}`);
            browser.test.notifyFail("done");
          }
        }
      }''', True)
