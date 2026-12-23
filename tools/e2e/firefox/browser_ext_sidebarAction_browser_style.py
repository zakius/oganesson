"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sidebarAction_browser_style.js.

Firefox's sidebar opens as the add-on installs; here head.show_sidebar() opens
it, from a page of the add-on's own, as it has no background. The new
foreground tab is a new tab at about:blank (open_tab()). The add-ons' code is
Firefox's, as it is.
"""

from firefox import head
from extension_test_utils import JS, FirefoxTest

SIDEBAR_SCRIPT = JS('''function sidebarScript() {
    browser.test.onMessage.addListener((msgName, info, assertMessage) => {
      if (msgName !== "check-style") {
        browser.test.notifyFail("sidebar-browser-style");
      }

      let style = window.getComputedStyle(document.getElementById("button"));
      let buttonBackgroundColor = style.backgroundColor;
      let browserStyleBackgroundColor = "rgb(9, 150, 248)";
      if (!("browser_style" in info) || info.browser_style) {
        browser.test.assertEq(
          browserStyleBackgroundColor,
          buttonBackgroundColor,
          assertMessage
        );
      } else {
        browser.test.assertTrue(
          browserStyleBackgroundColor !== buttonBackgroundColor,
          assertMessage
        );
      }

      browser.test.notifyPass("sidebar-browser-style");
    });
    browser.test.sendMessage("sidebar-ready");
  }''')


class SidebarActionBrowserStyleTest(FirefoxTest):

    def sidebar_browser_style(self, sidebar_action, assert_message):
        """testSidebarBrowserStyle()"""
        extension = self.load_extension(
            manifest={'sidebar_action': sidebar_action},
            files={
                'panel.html': '''
        <!DOCTYPE html>
        <html>
          <button id="button" name="button" class="browser-style default">Default</button>
          <script src="panel.js" type="text/javascript"></script>
        </html>''',
                'panel.js': SIDEBAR_SCRIPT,
            })
        tab = self.open_tab('about:blank')

        extension.startup()
        head.show_sidebar(self, extension)
        extension.await_message('sidebar-ready')

        extension.send_message('check-style', sidebar_action, assert_message)
        extension.await_finish('sidebar-browser-style')

        extension.unload()
        self.browser.close_target(tab)

    def test_01_sidebar_without_setting_browser_style(self):
        self.sidebar_browser_style(
            {'default_panel': 'panel.html'},
            'Expected correct style when browser_style is excluded')

    def test_02_sidebar_with_browser_style_set_to_true(self):
        self.sidebar_browser_style(
            {'default_panel': 'panel.html', 'browser_style': True},
            'Expected correct style when browser_style is set to `true`')

    def test_03_sidebar_with_browser_style_set_to_false(self):
        self.sidebar_browser_style(
            {'default_panel': 'panel.html', 'browser_style': False},
            'Expected no style when browser_style is set to `false`')
