"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_inIncognitoContext_window.html.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest

BACKGROUND = JS(r'''function background() {
  browser.runtime.onMessage.addListener(msg => {
    browser.test.assertEq(true, msg, "inIncognitoContext is true");
    browser.test.notifyPass("inIncognitoContext");
  });

  browser.windows.create({url: browser.runtime.getURL("/tab.html"), incognito: true});
}''')

TAB_SCRIPT = JS(r'''function tabScript() {
  browser.runtime.sendMessage(browser.extension.inIncognitoContext);
}''')

TAB_HTML = '''<!DOCTYPE html><html><head>
        <meta charset="utf-8">
        <script src="tab.js"></script>
      </head></html>'''


class InIncognitoContextWindowTest(MochitestTest):

    def test_01_in_incognito_context_true(self):
        extension = self.load_extension(
            background=BACKGROUND,
            files={
                'tab.js': TAB_SCRIPT,
                'tab.html': TAB_HTML,
            },
            incognito_override='spanning')

        extension.startup()
        extension.await_finish('inIncognitoContext')
        extension.unload()
