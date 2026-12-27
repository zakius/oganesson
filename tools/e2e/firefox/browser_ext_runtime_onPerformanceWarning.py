"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_runtime_onPerformanceWarning.js.

Firefox's test sends made-up hang reports. The port makes real hangs, as
test_ext_runtime_onPerformanceWarning.py does: of the add-on's content script in
two tabs, of another add-on's, and of a page's own script. Left out: a report
for no tab, which a content script here can't give, and the notification bar at
the end, as this browser has a dialog of Chromium's."""

import json

from extension_test_utils import JS, FirefoxTest
from firefox.test_ext_runtime_onPerformanceWarning import (HANG_ARGS, HANG_ON_CLICK,
                                                           click_and_hang)
from harness import wait_for

# Firefox's, and the ID of the active tab.
BACKGROUND = '''function background() {
  let onPerformanceWarningDetails = null;

  browser.runtime.onPerformanceWarning.addListener(details => {
    onPerformanceWarningDetails = details;
  });

  browser.test.onMessage.addListener(async message => {
    if (message === "get-on-performance-warning-details") {
      browser.test.sendMessage(
        "on-performance-warning-details",
        onPerformanceWarningDetails
      );
      onPerformanceWarningDetails = null;
    }
    if (message === "get-tab-id") {
      const [tab] = await browser.tabs.query({ active: true });
      browser.test.sendMessage("tab-id", tab.id);
    }
  });
}'''

HTML = {'Content-Type': 'text/html'}
EMPTY_PAGE = (200, HTML, b'<!DOCTYPE html><p>Page</p>')


class RuntimeOnPerformanceWarningTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, *HANG_ARGS)
    hosts = ('example.com',)
    routes = {
        '/first.html': EMPTY_PAGE,
        '/second.html': EMPTY_PAGE,
        '/other.html': EMPTY_PAGE,
        '/page.html': (200, HTML, f'<!DOCTYPE html><p>Page</p>'
                                  f'<script>{JS(HANG_ON_CLICK)}</script>'.encode()),
    }

    def load_hanging_extension(self, *paths):
        extension = self.load_extension(
            manifest={'content_scripts': [{
                'js': ['contentscript.js'],
                'matches': [f'http://example.com{path}' for path in paths],
            }]},
            background=JS(BACKGROUND), files={'contentscript.js': JS(HANG_ON_CLICK)})
        extension.startup()
        return extension

    def details(self, extension):
        extension.send_message('get-on-performance-warning-details')
        return extension.await_message('on-performance-warning-details')

    def hang_new_tab(self, path):
        url = f'http://example.com{path}'
        page = self.open_tab(url)
        page.close()
        self.addCleanup(self.browser.close_target, page)
        click_and_hang(self, url)

    def expect_warning(self, extension):
        """The warning about the active tab."""
        extension.send_message('get-tab-id')
        tab_id = extension.await_message('tab-id')
        details = wait_for(lambda: self.details(extension), what='runtime.onPerformanceWarning')
        self.is_(json.dumps(details, sort_keys=True), json.dumps({
            'category': 'content_script',
            'severity': 'high',
            'description': 'Slow extension content script caused a page hang, user was warned.',
            'tabId': tab_id,
        }, sort_keys=True), 'runtime.onPerformanceWarning fired with correct details')

    def expect_none(self, extension):
        self.is_(self.details(extension), None, "runtime.onPerformanceWarning didn't fire")

    def test_01_should_fire_on_process_hang_report(self):
        extension = self.load_hanging_extension('/first.html', '/second.html')
        other = self.load_hanging_extension('/other.html')
        self.expect_none(extension)

        self.hang_new_tab('/first.html')
        self.expect_warning(extension)

        # Another add-on's content script.
        self.hang_new_tab('/other.html')
        self.expect_warning(other)
        self.expect_none(extension)

        # The page's own script.
        self.hang_new_tab('/page.html')
        self.expect_none(extension)
        self.expect_none(other)

        self.hang_new_tab('/second.html')
        self.expect_warning(extension)
        self.expect_none(other)

        extension.unload()
        other.unload()
