"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_optionsPage_browser_style.js.

The add-ons' code is Firefox's, as it is. runtime.openOptionsPage() shows the
options page where the browser shows it: in the chrome://extensions dialog,
whose page is a DevTools target of the type "webview", which
extension.send_message() reaches too. The new foreground tab is a new tab at
about:blank (open_tab()).

Left out: requestLongerTimeout(2), the length of Firefox's test harness's
timeout.
"""

from extension_test_utils import JS, FirefoxTest

OPTIONS_SCRIPT = JS('''function optionsScript() {
    browser.test.onMessage.addListener((msgName, optionsUI, assertMessage) => {
      if (msgName !== "check-style") {
        browser.test.notifyFail("options-ui-browser_style");
      }

      let browserStyle =
        !("browser_style" in optionsUI) || optionsUI.browser_style;

      function verifyButton(buttonElement, expected) {
        let buttonStyle = window.getComputedStyle(buttonElement);
        let buttonBackgroundColor = buttonStyle.backgroundColor;
        if (browserStyle && expected.hasBrowserStyleClass) {
          browser.test.assertEq(
            "rgb(9, 150, 248)",
            buttonBackgroundColor,
            assertMessage
          );
        } else {
          browser.test.assertTrue(
            buttonBackgroundColor !== "rgb(9, 150, 248)",
            assertMessage
          );
        }
      }

      function verifyCheckboxOrRadio(element, expected) {
        let style = window.getComputedStyle(element);
        let styledBackground = element.checked
          ? "rgb(9, 150, 248)"
          : "rgb(255, 255, 255)";
        if (browserStyle && expected.hasBrowserStyleClass) {
          browser.test.assertEq(
            styledBackground,
            style.backgroundColor,
            assertMessage
          );
        } else {
          browser.test.assertTrue(
            style.backgroundColor != styledBackground,
            assertMessage
          );
        }
      }

      let normalButton = document.getElementById("normalButton");
      let browserStyleButton = document.getElementById("browserStyleButton");
      verifyButton(normalButton, { hasBrowserStyleClass: false });
      verifyButton(browserStyleButton, { hasBrowserStyleClass: true });

      let normalCheckbox1 = document.getElementById("normalCheckbox1");
      let normalCheckbox2 = document.getElementById("normalCheckbox2");
      let browserStyleCheckbox = document.getElementById(
        "browserStyleCheckbox"
      );
      verifyCheckboxOrRadio(normalCheckbox1, { hasBrowserStyleClass: false });
      verifyCheckboxOrRadio(normalCheckbox2, { hasBrowserStyleClass: false });
      verifyCheckboxOrRadio(browserStyleCheckbox, {
        hasBrowserStyleClass: true,
      });

      let normalRadio1 = document.getElementById("normalRadio1");
      let normalRadio2 = document.getElementById("normalRadio2");
      let browserStyleRadio = document.getElementById("browserStyleRadio");
      verifyCheckboxOrRadio(normalRadio1, { hasBrowserStyleClass: false });
      verifyCheckboxOrRadio(normalRadio2, { hasBrowserStyleClass: false });
      verifyCheckboxOrRadio(browserStyleRadio, { hasBrowserStyleClass: true });

      browser.test.notifyPass("options-ui-browser_style");
    });
    browser.test.sendMessage("options-ui-ready");
  }''')

OPTIONS_HTML = '''
        <!DOCTYPE html>
        <html>
          <button id="normalButton" name="button" class="default">Default</button>
          <button id="browserStyleButton" name="button" class="browser-style default">Default</button>

          <input id="normalCheckbox1" type="checkbox"/>
          <input id="normalCheckbox2" type="checkbox"/><label>Checkbox</label>
          <div class="browser-style">
            <input id="browserStyleCheckbox" type="checkbox"><label for="browserStyleCheckbox">Checkbox</label>
          </div>

          <input id="normalRadio1" type="radio"/>
          <input id="normalRadio2" type="radio"/><label>Radio</label>
          <div class="browser-style">
            <input id="browserStyleRadio" checked="" type="radio"><label for="browserStyleRadio">Radio</label>
          </div>

          <script src="options.js" type="text/javascript"></script>
        </html>'''


class OptionsPageBrowserStyleTest(FirefoxTest):

    def options_browser_style(self, options_ui, assert_message):
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
                'options_ui': options_ui,
            },
            files={
                'options.html': OPTIONS_HTML,
                'options.js': OPTIONS_SCRIPT,
            },
            background=JS('''function background() {
      browser.runtime.openOptionsPage();
    }'''))

        tab = self.open_tab('about:blank')

        extension.startup()
        extension.await_message('options-ui-ready')

        extension.send_message('check-style', options_ui, assert_message)
        extension.await_finish('options-ui-browser_style')
        self.browser.close_target(tab)

        extension.unload()

    def test_01_options_without_setting_browser_style(self):
        self.options_browser_style(
            {
                'page': 'options.html',
            },
            'Expected correct style when browser_style is excluded')

    def test_02_options_with_browser_style_set_to_true(self):
        self.options_browser_style(
            {
                'page': 'options.html',
                'browser_style': True,
            },
            'Expected correct style when browser_style is set to `true`')

    def test_03_options_with_browser_style_set_to_false(self):
        self.options_browser_style(
            {
                'page': 'options.html',
                'browser_style': False,
            },
            'Expected no style when browser_style is set to `false`')
