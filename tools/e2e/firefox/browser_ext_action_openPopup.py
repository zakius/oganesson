"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_action_openPopup.js.

The add-ons' code is Firefox's, as it is. https://example.com is a local
HTTPS server here. Firefox's panels are this browser's: the page's context
menu, the app menu, which its button in the toolbar opens, and the prompt for
a page's Notification.requestPermission(), which the port calls as after a
click in the page, where Firefox turns its pref
dom.webnotifications.requireuserinteraction off.
"""

from extension_test_utils import JS
from firefox import head, head_browserAction
from harness import wait_for

CONTEXT_PATH = f'{head.DIR}context.html'


class ActionOpenPopupTest(head.HttpsTest):
    https_routes = {
        '/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>example.com</title>'),
        CONTEXT_PATH: (200, {'Content-Type': 'text/html'}, head.CONTEXT_HTML),
    }

    # Through this test we open various browser UI panels and verify that the
    # popup cannot be opened through action.openPopup().
    def assert_cannot_open_popup(self):
        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
                'action': {'default_popup': 'popup.html'},
            },
            files={
                'popup.html': '<script src="popup.js"></script>',
                'popup.js': 'browser.test.fail("Action popup unexpectedly opened!");',
            },
            background=JS('''async function background() {
      await browser.test.assertRejects(
        browser.action.openPopup(),
        "openPopup() cannot be called while another panel is open",
        "openPopup() should refuse to open popup"
      );
      browser.test.sendMessage("done");
    }'''))
        extension.startup()
        extension.await_message('done')
        extension.unload()

    def assert_can_open_popup(self):
        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
                'action': {'default_popup': 'popup.html'},
            },
            files={
                'popup.html': '<script src="popup.js"></script>',
                'popup.js': 'browser.test.sendMessage("popup_opened");',
            },
            background=JS('''async function background() {
      await browser.action.openPopup();
      browser.test.sendMessage("openPopup_resolved");
    }'''))
        extension.startup()
        extension.await_message('openPopup_resolved')
        extension.await_message('popup_opened')
        head_browserAction.close_browser_action(self, extension)
        extension.unload()

    def test_01_contextmenu_in_content(self):
        page = self.open_tab(f'https://example.com{CONTEXT_PATH}')
        self.addCleanup(self.browser.close_target, page)
        head.open_context_menu(self, page)
        self.addCleanup(head.close_context_menu, self)

        self.assert_cannot_open_popup()

    def test_02_appmenu(self):
        self.browser.click_view(head.window_view(self, 'BrowserAppMenuButton'))
        head.first_menu(self)
        self.addCleanup(head.close_context_menu, self)

        self.assert_cannot_open_popup()

    def test_03_notification_permission(self):
        page = self.open_tab('https://example.com/?request_notification_perm')
        self.addCleanup(self.browser.close_target, page)
        page.eval('void Notification.requestPermission()')
        # Waiting for permission prompt to show up
        self.browser.wait_view('MdTextButton', Text='Allow')

        self.assert_cannot_open_popup()

    # Sanity check: Check that other tests above did not pass trivially due to
    # action.openPopup() always failing, by checking that openPopup() can work.
    def test_04_popup_can_open(self):
        # When the tab closes, so does the permission prompt.
        wait_for(lambda: not any(view.visible for view in
                                 self.browser.views('MdTextButton', Text='Allow')),
                 what='the permission prompt to close')
        self.assert_can_open_popup()
