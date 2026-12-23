"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_webNavigation_onCreatedNavigationTarget_contextmenu.js.

The add-on's code is Firefox's, as it is. Firefox's items "Open in New Tab"
and "Open in New Window" are "Open link in new tab" and "Open link in new
window" in this browser's menu."""

from extension_test_utils import JS
from firefox import head, head_webNavigation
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


class WebNavigationOnCreatedNavigationTargetContextMenuTest(
        head_webNavigation.CreatedNavigationTargetTest):

    def click_context_menu_item(self, page, selector, label, frame_index):
        """clickContextMenuItem()."""
        menu = head.open_context_menu(self, page, selector, frame_index)
        items = menu.by_label(label)
        self.assertEqual(len(items), 1, f'found contextMenu item for "{label}"')
        head.close_extension_context_menu(self, items[0])

    def run_context_menu(self, suffix='', frame_index=None):
        """Both tasks: the menu on the page's links, or on its subframe's,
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

        # Open link in a new tab from the context menu
        self.run_created_navigation_target_test(
            extension,
            lambda: self.click_context_menu_item(
                tab, f'#test-create-new-tab-from-context-menu{suffix}',
                'Open link in new tab', frame_index),
            url=f'{OPENED_PAGE}#new-tab-from-context-menu{suffix}', **expected)

        # Open link in a new window from the context menu
        self.run_created_navigation_target_test(
            extension,
            lambda: self.click_context_menu_item(
                tab, f'#test-create-new-window-from-context-menu{suffix}',
                'Open link in new window', frame_index),
            url=f'{OPENED_PAGE}#new-window-from-context-menu{suffix}', **expected)

        self.browser.close_target(tab)

        extension.unload()

    def test_01_on_created_navigation_target_from_context_menu(self):
        self.run_context_menu()

    def test_02_on_created_navigation_target_from_context_menu_subframe(self):
        self.run_context_menu('-subframe', frame_index=0)
