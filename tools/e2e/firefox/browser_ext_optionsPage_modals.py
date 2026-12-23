"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_optionsPage_modals.js.

The add-on's code is Firefox's, as it is. The alert is a view of the browser
with a message box, and the user clicks its OK. The title of Firefox's prompt
names the add-on ("The page at TestExtName says:"), and so must this one's.
Left out: the prompt's principal, a Gecko internal.
"""

from extension_test_utils import JS, FirefoxTest
from firefox.head_options_ui import BACKGROUND
from harness import wait_for


class OptionsPageModalsTest(FirefoxTest):

    def test_tab_options_modals(self):
        extension = self.load_extension(
            use_addon_manager='temporary',
            manifest={
                'permissions': ['tabs'],
                'options_ui': {
                    'page': 'options.html',
                },
                'name': 'TestExtName',
            },
            files={
                'options.html': '''<!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
            <script src="options.js" type="text/javascript"></script>
          </head>
        </html>''',
                'options.js': JS('''function optionsScript() {
    try {
      alert("WebExtensions OptionsUI Page Modal");

      browser.test.notifyPass("options-ui-modals");
    } catch (error) {
      browser.test.log(`Error: ${error} :: ${error.stack}`);
      browser.test.notifyFail("options-ui-modals");
    }
  }'''),
            },
            background=BACKGROUND)

        extensions_tab = self.browser.new_tab('chrome://extensions')
        extensions_tab.wait_loaded('chrome://extensions')

        extension.startup()
        self.browser.wait_view('MessageBoxView')
        titles = [view['Text'] or '' for view in self.browser.views('Label') if view.visible]
        self.check(any('TestExtName' in title for title in titles),
                   f'Got the expected title on the modal prompt dialog: {titles}')

        def closed():
            for button in self.browser.views('MdTextButton', Text='OK'):
                if button.visible:
                    self.browser.click_view(button)
            return not self.browser.views('MessageBoxView')
        wait_for(closed, interval=0.5, what='the modal prompt to close')
        extension.await_finish('options-ui-modals')

        self.browser.close_target(extensions_tab)
        extension.unload()
