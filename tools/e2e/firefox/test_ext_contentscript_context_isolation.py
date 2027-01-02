"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_context_isolation.js.

Keep the page's event suppression, restoration and unload. Its dump
goes to the console and Permissions-Policy allows the unload listener.
Left out Gecko's ExtensionContent context, contentWindow, sandbox and
callOnClose checks and its process reuse pref. The page needs the
content script's exportFunction (dubna#100)."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import DUMMY, start_with_error_reports


class ContextIsolationTest(FirefoxTest):
    # The bundled uBlock Origin restarts itself at first, which drops the pages
    # kept for Back.
    wait_ubo = True
    hosts = ('example.com', 'example.org')
    routes = {
        '/dummy': DUMMY,
        '/bfcachetestpage': (200, {
            'Content-Type': 'text/html;charset=utf-8',
            'Permissions-Policy': 'unload=(self)',
        }, rb'''<!DOCTYPE html>
<script>
  window.addEventListener("pageshow", (event) => {
    event.stopImmediatePropagation();
    console.log("pageshow fired with persisted=" + event.persisted + "\n");
    if (window.browserTestSendMessage) {
      browserTestSendMessage("content-script-show");
    }
  });
  window.addEventListener("pagehide", (event) => {
    event.stopImmediatePropagation();
    if (window.browserTestSendMessage) {
      console.log("pagehide fired with persisted=" + event.persisted + "\n");
      if (event.persisted) {
        browserTestSendMessage("content-script-hide");
      } else {
        browserTestSendMessage("content-script-unload");
      }
    }
  }, true);
</script>'''),
    }

    def test_contentscript_context_isolation(self):
        url = 'http://example.com/bfcachetestpage'
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': [url], 'js': ['content_script.js']}]},
            files={'content_script.js': JS('''function contentScript() {
    browser.test.sendMessage("content-script-ready");

    exportFunction(browser.test.sendMessage, window, {
      defineAs: "browserTestSendMessage",
    });

    window.addEventListener("pageshow", () => {
      browser.test.fail(
        "pageshow should have been suppressed by stopImmediatePropagation"
      );
    });
    window.addEventListener(
      "pagehide",
      () => {
        browser.test.fail(
          "pagehide should have been suppressed by stopImmediatePropagation"
        );
      },
      true
    );
  }''')})
        page = self.open_tab(url)
        start_with_error_reports(extension, 'content_script.js')
        extension.await_message('content-script-ready')
        self.load_url(page, 'http://example.org/dummy?noscripthere1')
        extension.await_message('content-script-hide')
        page.back()
        extension.await_message('content-script-show')
        page.eval('window.addEventListener("unload", () => {})')
        self.load_url(page, 'http://example.org/dummy?noscripthere2')
        extension.await_message('content-script-unload')
        self.browser.close_target(page)
        extension.unload()
