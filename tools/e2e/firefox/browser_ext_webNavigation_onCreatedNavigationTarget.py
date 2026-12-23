"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_webNavigation_onCreatedNavigationTarget.js.

The add-on's code is Firefox's, as it is. The clicks are real ones on the
links, with the keys held."""

from extension_test_utils import JS
from firefox import head_webNavigation
from firefox.head_webNavigation import OPENED_PAGE, SOURCE_PAGE

BACKGROUND = JS('''async function background() {
  const tabs = await browser.tabs.query({ active: true, currentWindow: true });
  const sourceTabId = tabs[0].id;

  const sourceTabFrames = await browser.webNavigation.getAllFrames({
    tabId: sourceTabId,
  });

  browser.webNavigation.onCreatedNavigationTarget.addListener(msg => {
    browser.test.sendMessage("webNavOnCreated", msg);
  });

  browser.webNavigation.onCompleted.addListener(async msg => {
    // NOTE: checking the url is currently necessary because of Bug 1252129
    // ( Filter out webNavigation events related to new window initialization phase).
    if (msg.tabId !== sourceTabId && msg.url !== "about:blank") {
      await browser.tabs.remove(msg.tabId);
      browser.test.sendMessage("webNavOnCompleted", msg);
    }
  });

  browser.tabs.onCreated.addListener(tab => {
    browser.test.sendMessage("tabsOnCreated", tab.id);
  });

  browser.test.sendMessage("expectedSourceTab", {
    sourceTabId,
    sourceTabFrames,
  });
}''')


class WebNavigationOnCreatedNavigationTargetTest(head_webNavigation.CreatedNavigationTargetTest):

    def run_mouse_clicks(self, suffix='', frame_index=None):
        """Both tasks: the clicks on the page's links, or on its subframe's,
        whose IDs and targets end in `suffix`."""
        tab = self.open_tab(SOURCE_PAGE)

        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'permissions': ['webNavigation'],
            })

        extension.startup()

        expected_source_tab = extension.await_message('expectedSourceTab')
        frame = 0 if frame_index is None else frame_index + 1
        expected = {
            'source_tab_id': expected_source_tab['sourceTabId'],
            'source_frame_id': expected_source_tab['sourceTabFrames'][frame]['frameId'],
        }

        # Open link in a new tab using Ctrl-click
        self.run_created_navigation_target_test(
            extension,
            lambda: self.click_link(tab, f'#test-create-new-tab-from-mouse-click{suffix}',
                                    ['ctrlKey'], frame_index),
            url=f'{OPENED_PAGE}#new-tab-from-mouse-click{suffix}', **expected)

        # Open link in a new window using Shift-click
        self.run_created_navigation_target_test(
            extension,
            lambda: self.click_link(tab, f'#test-create-new-window-from-mouse-click{suffix}',
                                    ['shiftKey'], frame_index),
            url=f'{OPENED_PAGE}#new-window-from-mouse-click{suffix}', **expected)

        # Open link with target="_blank" in a new tab using click
        self.run_created_navigation_target_test(
            extension,
            lambda: self.click_link(tab, f'#test-create-new-tab-from-targetblank-click{suffix}',
                                    frame_index=frame_index),
            url=f'{OPENED_PAGE}#new-tab-from-targetblank-click{suffix}', **expected)

        self.browser.close_target(tab)

        extension.unload()

    def test_01_on_created_navigation_target_from_mouse_click(self):
        self.run_mouse_clicks()

    def test_02_on_created_navigation_target_from_mouse_click_subframe(self):
        self.run_mouse_clicks('-subframe', frame_index=0)
