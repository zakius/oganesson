"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_brokenlinks.js.

The add-ons' code is Firefox's. Left out: testXPIMissingBackGroundScript.
Chromium refuses to load an add-on whose background script is missing, with
an error that names the file; Firefox loads it without a background."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''function background() {
  browser.test.sendMessage("ready", browser.runtime.getURL("page.html"));
}''')

PAGE_SCRIPT = JS(r'''async function pageScript() {
  browser.test.sendMessage("pageReady");
}''')


class BrokenlinksTest(FirefoxTest):

    # This test extension includes a page with a missing script. The
    # extension should install/uninstall cleanly without causing hangs.
    def test_01_XPIMissingPageScript(self):
        extension = self.load_extension(
            background=BACKGROUND,
            files={
                'page.html': '''<html><head>
                    <script src="missing.js"></script>
                    <script src="page.js"></script>
                    </head></html>''',
                'page.js': PAGE_SCRIPT,
            })

        extension.startup()
        url = extension.await_message('ready')
        self.open_tab(url)
        extension.await_message('pageReady')
        # The page closes with the add-on.
        extension.unload()
