"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_action_openPopup_tabPreview.js.

The add-on's code is Firefox's, as it is. https://example.com/ is a local
HTTPS server here. Firefox's tab preview is this browser's tab hover card
(Chromium's TabHoverCardBubbleView), which the mouse over a tab opens; it
closes as the mouse moves off the tab strip.

Left out: test_tab_group_preview_does_not_block_openPopup, for the preview of
a collapsed tab group, which this browser doesn't have, and Firefox's prefs
for its previews and their delay.
"""

from extension_test_utils import JS
from firefox import head, head_browserAction
from harness import wait_for


class ActionOpenPopupTabPreviewTest(head.HttpsTest):

    def preview_is_open(self):
        return any(view.visible for view in self.browser.views('TabHoverCardBubbleView'))

    def test_01_tab_preview_does_not_block_openPopup(self):
        tab = self.open_tab('https://example.com/')
        self.addCleanup(self.browser.close_target, tab)

        tabs = self.browser.wait_settled(
            lambda: sorted((view for view in self.browser.views('Tab') if view.visible),
                           key=lambda view: view.bounds['x']),
            what='the tab strip')
        x, y = tabs[0].center
        self.browser.xdotool('mousemove', str(x), str(y))
        wait_for(self.preview_is_open, what='the tab preview')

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

        # openPopup() ignores the preview rather than dismissing it: the preview is
        # still owned by the pointer, and moving the pointer away still hides it.
        self.is_(self.preview_is_open(), True, 'the tab preview is still open')

        head_browserAction.close_browser_action(self, extension)
        extension.unload()

        x, y = head.window_view(self, 'ContentsWebView').center
        self.browser.xdotool('mousemove', str(x), str(y))
        wait_for(lambda: not self.preview_is_open(), what='the tab preview to close')
