"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_runtime_setUninstallURL.js.

The add-ons' code is Firefox's, as it is. Where Firefox's test counts on
BrowserTestUtils to complain about a tab that opens, the port compares the tabs
a second after the add-on is gone."""

import time

from extension_test_utils import JS, FirefoxTest
from harness import Page, wait_for

BADARGS_BACKGROUND = JS(r'''async function background() {
  await browser.test.assertRejects(
    browser.runtime.setUninstallURL("this is not a url"),
    /Invalid URL/,
    "setUninstallURL with an invalid URL should fail"
  );

  await browser.test.assertRejects(
    browser.runtime.setUninstallURL("file:///etc/passwd"),
    /must have the scheme http or https/,
    "setUninstallURL with an illegal URL should fail"
  );

  browser.test.notifyPass("setUninstallURL bad params");
}''')

EMPTY_URL_BACKGROUND = JS(r'''async function backgroundScript() {
  await browser.runtime.setUninstallURL("");
  browser.tabs.create({ url: "http://example.com/addon_loaded" });
}''')

NULL_URL_BACKGROUND = JS(r'''async function backgroundScript() {
  await browser.runtime.setUninstallURL(null);
  browser.tabs.create({ url: "http://example.com/addon_loaded" });
}''')

URL_BACKGROUND = JS(r'''async function backgroundScript() {
  await browser.runtime.setUninstallURL(
    "http://example.com/addon_uninstalled"
  );
  browser.tabs.create({ url: "http://example.com/addon_loaded" });
}''')


class RuntimeSetUninstallURLTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {path: (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>add-on</title>')
              for path in ('/addon_loaded', '/addon_uninstalled')}

    def wait_for_new_tab(self, url):
        """BrowserTestUtils.waitForNewTab()."""
        return Page(wait_for(
            lambda: next((target for target in self.browser.targets()
                          if target['type'] == 'page' and target['url'] == url), None),
            what=f'a tab at {url}'))

    def install(self, id_, background):
        """makeAndInstallXPI()."""
        extension = self.load_extension(
            manifest={'browser_specific_settings': {'gecko': {'id': id_}}},
            background=background)
        extension.startup()
        # Our test extension opens a new tab to signal that the background
        # script has executed.
        self.browser.close_target(self.wait_for_new_tab('http://example.com/addon_loaded'))
        return extension

    def test_01_setuninstallurl_badargs(self):
        extension = self.load_extension(background=BADARGS_BACKGROUND)
        extension.startup()
        extension.await_finish()
        extension.unload()

    # Test the documented behavior of setUninstallURL() that passing an
    # empty string is equivalent to not setting an uninstall URL
    # (i.e., no new tab is opened upon uninstall)
    def test_02_setuninstall_empty_url(self):
        self.check_no_uninstall_tab('test_uinstallurl2@tests.mozilla.org', EMPTY_URL_BACKGROUND)

    # Test the documented behavior of setUninstallURL() that passing a null
    # value is equivalent to not setting an uninstall URL
    def test_04_setuninstall_null_url(self):
        self.check_no_uninstall_tab('test_uinstallurl2@tests.mozilla.org', NULL_URL_BACKGROUND)

    def check_no_uninstall_tab(self, id_, background):
        extension = self.install(id_, background)

        def tabs():
            return sorted(target['id'] for target in self.browser.targets()
                          if target['type'] == 'page')

        before = tabs()
        extension.unload()
        time.sleep(1)
        self.is_(tabs(), before, 'no tab opened')

    def test_03_setuninstallurl(self):
        extension = self.install('test_uinstallurl@tests.mozilla.org', URL_BACKGROUND)

        extension.unload()

        # look for a new tab with the uninstall url.
        self.browser.close_target(self.wait_for_new_tab('http://example.com/addon_uninstalled'))
