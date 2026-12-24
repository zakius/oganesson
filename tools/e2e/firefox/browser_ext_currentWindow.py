"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_currentWindow.js.

The add-on's code is Firefox's, as it is. The two windows keep their blank tab,
where Firefox loads about:robots and about:config."""

from extension_test_utils import JS
from firefox import head, head_browserAction, head_pageAction
from firefox.head_tabs import TabsTest

GENERIC_CHECKER = JS('''function genericChecker() {
  let kind = "background";
  let path = window.location.pathname;
  if (path.includes("/popup.html")) {
    kind = "popup";
  } else if (path.includes("/page.html")) {
    kind = "page";
  }

  browser.test.onMessage.addListener((msg, ...args) => {
    if (msg == kind + "-check-current1") {
      browser.tabs.query(
        {
          currentWindow: true,
        },
        function (tabs) {
          browser.test.sendMessage("result", tabs[0].windowId);
        }
      );
    } else if (msg == kind + "-check-current2") {
      browser.tabs.query(
        {
          windowId: browser.windows.WINDOW_ID_CURRENT,
        },
        function (tabs) {
          browser.test.sendMessage("result", tabs[0].windowId);
        }
      );
    } else if (msg == kind + "-check-current3") {
      browser.windows.getCurrent(function (window) {
        browser.test.sendMessage("result", window.id);
      });
    } else if (msg == kind + "-open-page") {
      browser.tabs.create({
        windowId: args[0],
        url: browser.runtime.getURL("page.html"),
      });
    } else if (msg == kind + "-close-page") {
      browser.tabs.query(
        {
          windowId: args[0],
        },
        tabs => {
          let tab = tabs.find(tab => tab.url.includes("/page.html"));
          browser.tabs.remove(tab.id, () => {
            browser.test.sendMessage("closed");
          });
        }
      );
    }
  });
  browser.test.sendMessage(kind + "-ready");
}''')


class CurrentWindowTest(TabsTest):

    def focus_window(self, window_id):
        """focusWindow()."""
        def window_of(target):
            return self.browser.browser_call('Browser.getWindowForTarget',
                                             targetId=target['id'])['windowId']
        tab = next(target for target in self.browser.targets()
                   if target['type'] == 'page' and window_of(target) == window_id)
        self.browser.browser_call('Target.activateTarget', targetId=tab['id'])

    def test_01_current_window(self):
        win_id1 = head.open_new_browser_window(self)
        win_id2 = head.open_new_browser_window(self)

        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
                'browser_action': {
                    'default_popup': 'popup.html',
                    'default_area': 'navbar',
                },
            },
            files={
                'page.html': """
      <!DOCTYPE html>
      <html><body>
      <script src="page.js"></script>
      </body></html>
      """,
                'page.js': GENERIC_CHECKER,
                'popup.html': """
      <!DOCTYPE html>
      <html><body>
      <script src="popup.js"></script>
      </body></html>
      """,
                'popup.js': GENERIC_CHECKER,
            },
            background=GENERIC_CHECKER)
        extension.startup()
        extension.await_message('background-ready')

        def check_window(kind, win_id, name):
            for check in 1, 2, 3:
                extension.send_message(f'{kind}-check-current{check}')
                self.assertEqual(extension.await_message('result'), win_id,
                                 f'{name} is on top (check {check}) [{kind}]')

        def check_popup(win_id, name, window):
            """triggerPopup() with its checkWindow(). `window` counts the
            windows from the oldest, the browser's first one being 0."""
            buttons = {view.widget: view for view in self.browser.views('ToolbarActionView')
                       if view.visible}
            self.browser.click_view(buttons[sorted(buttons)[window]])
            head_pageAction.await_extension_panel(self, extension)
            extension.await_message('popup-ready')
            check_window('popup', win_id, name)
            head_browserAction.close_browser_action(self, extension)

        # The new add-on's button has come to every window's toolbar.
        head.action_button(self)

        self.focus_window(win_id1)
        check_window('background', win_id1, 'win1')
        check_popup(win_id1, 'win1', 1)

        self.focus_window(win_id2)
        check_window('background', win_id2, 'win2')
        check_popup(win_id2, 'win2', 2)

        def trigger_page(win_id, name):
            extension.send_message('background-open-page', win_id)
            extension.await_message('page-ready')
            check_window('page', win_id, name)
            extension.send_message('background-close-page', win_id)
            extension.await_message('closed')

        trigger_page(win_id1, 'win1')
        trigger_page(win_id2, 'win2')

        extension.unload()

        head.close_window(self, win_id1)
        head.close_window(self, win_id2)
