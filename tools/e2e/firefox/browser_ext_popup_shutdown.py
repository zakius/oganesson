"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_popup_shutdown.js.

The add-on's code is Firefox's, as it is. The clicks are real ones, on the
add-on's toolbar button, on its row in the Extensions menu (Firefox's add-ons
panel, once the button is unpinned) and on its page action's button. Firefox's
popup panel is the popup bubble here: it and the popup's page are gone after
the unload (head_pageAction.wait_popup_hidden()).
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_browserAction, head_pageAction


class PopupShutdownTest(FirefoxTest):

    def get_extension(self):
        return self.load_extension(
            background=JS('''async function () {
      let [tab] = await browser.tabs.query({
        active: true,
        currentWindow: true,
      });
      await browser.pageAction.show(tab.id);
      browser.test.sendMessage("pageAction ready");
    }'''),

            manifest={
                'browser_action': {
                    'default_popup': 'popup.html',
                    'browser_style': False,
                },

                'page_action': {
                    'default_popup': 'popup.html',
                    'browser_style': False,
                },
            },

            files={
                'popup.html': '''<!DOCTYPE html>
        <html><head><meta charset="utf-8"></head></html>''',
            })

    def test_01_standalone_browser_action(self):
        # Test stand-alone browserAction popup
        extension = self.get_extension()
        extension.startup()
        extension.await_message('pageAction ready')

        head_browserAction.open_browser_action_panel(self, extension, pinned=True)

        extension.unload()

        # Panel should be removed from the document
        head_pageAction.wait_popup_hidden(self, extension)

    def test_02_menu_panel_browser_action(self):
        extension = self.get_extension()
        extension.startup()
        extension.await_message('pageAction ready')

        head.pin_to_toolbar(self, extension, False)

        head_browserAction.open_browser_action_panel(self, extension, pinned=False)

        extension.unload()

        # Panel should be closed
        head_pageAction.wait_popup_hidden(self, extension)

    def test_03_page_action(self):
        extension = self.get_extension()
        extension.startup()
        extension.await_message('pageAction ready')

        head.click_page_action(self, extension)
        head_pageAction.await_extension_panel(self, extension)

        extension.unload()

        # Panel should be removed from the document
        head_pageAction.wait_popup_hidden(self, extension)
