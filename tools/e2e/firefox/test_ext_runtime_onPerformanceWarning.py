"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_runtime_onPerformanceWarning.js.

Firefox's test sets the limit for content scripts to one second and lets the
warning come without input. Here a hang is Chromium's: a click waits for the
page for longer than HANG_ARGS says. So the content script hangs in its click
listener, in place of a browser.test message. The page is a tab here, so the
warning has its tabId, which Firefox's content page lacks."""

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

# The browser says that a page hangs once it has answered no input for a second,
# and then no ping for another one, in place of 15 seconds and one.
HANG_ARGS = ('--enable-features=RendererHangWatcher:delay/1s',)

BACKGROUND = '''function background() {
  browser.runtime.onPerformanceWarning.addListener(({ tabId, ...details }) => {
    browser.test.assertEq("number", typeof tabId, "The hung page is a tab.");
    browser.test.assertDeepEq(
      {
        category: "content_script",
        severity: "high",
        description:
          "Slow extension content script caused a page hang, user was warned.",
      },
      details,
      "Performance warning event contains expected details."
    );
    browser.test.notifyPass("performance-warning");
  });
}'''

OTHER_BACKGROUND = '''function otherBackground() {
  browser.runtime.onPerformanceWarning.addListener(() => {
    browser.test.fail(
      "Unexpected onPerformanceWarning fired for other extension"
    );
  });
}'''

# Also the script of a page. The title tells the test, which can't attach to
# the page, as the browser reports no hang of a page with DevTools attached.
HANG_ON_CLICK = '''function hangOnClick() {
  addEventListener("click", () => {
    const start = performance.now();
    while (performance.now() - start < 5000) {
      /* no-op */
    }
    document.title = "The hang is over";
  });
}'''


def click_and_hang(test, url):
    """Clicks on the active tab, at `url`, whose script then hangs, and waits
    until the hang is over."""
    test.browser.click_view(test.browser.wait_view('ContentsWebView'))
    wait_for(lambda: any(target['url'] == url and target['title'] == 'The hang is over'
                         for target in test.browser.targets()),
             timeout=30, what=f'the hang of {url} to end')


class RuntimeOnPerformanceWarningTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, *HANG_ARGS)
    hosts = ('example.com',)
    routes = {'/data/dummy_page.html': (200, {'Content-Type': 'text/html'},
                                        b'<!DOCTYPE html><p>Page</p>')}

    def test_01_should_fire_on_content_script_hang(self):
        extension = self.load_extension(
            manifest={'content_scripts': [{
                'js': ['contentscript.js'],
                'matches': ['http://example.com/*/dummy_page.html'],
                'run_at': 'document_start',
            }]},
            background=JS(BACKGROUND),
            files={'contentscript.js': JS(HANG_ON_CLICK)})
        extension.startup()
        other_extension = self.load_extension(background=JS(OTHER_BACKGROUND))
        other_extension.startup()

        url = 'http://example.com/data/dummy_page.html'
        page = self.open_tab(url)
        page.close()
        click_and_hang(self, url)
        extension.await_finish('performance-warning')

        extension.unload()
        other_extension.unload()
        self.browser.close_target(page)
