"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_webNavigation_onCreatedNavigationTarget_subframe_window_open.js.

The add-on's code is Firefox's, as it is."""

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

  browser.test.onMessage.addListener(({ type, code }) => {
    if (type === "execute-contentscript") {
      browser.tabs.executeScript(sourceTabId, { code: code });
    }
  });

  browser.test.sendMessage("expectedSourceTab", {
    sourceTabId,
    sourceTabFrames,
  });
}''')


class WebNavigationOnCreatedNavigationTargetSubframeWindowOpenTest(
        head_webNavigation.CreatedNavigationTargetTest):

    def test_01_window_open_from_subframe(self):
        tab1 = self.open_tab(SOURCE_PAGE)

        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'permissions': ['webNavigation', 'tabs', '<all_urls>'],
            })

        extension.startup()

        expected_source_tab = extension.await_message('expectedSourceTab')
        source_tab_id = expected_source_tab['sourceTabId']
        subframe_id = expected_source_tab['sourceTabFrames'][1]['frameId']

        # open a url in a new tab from subframe window.open call
        self.run_created_navigation_target_test(
            extension,
            lambda: self.execute_content_script(
                extension,
                "document.querySelector('iframe').contentWindow.open("
                f'"{OPENED_PAGE}#new-tab-from-window-open-subframe"); true;'),
            source_tab_id=source_tab_id,
            source_frame_id=subframe_id,
            url=f'{OPENED_PAGE}#new-tab-from-window-open-subframe')

        # open a url in a new window from subframe window.open call
        self.run_created_navigation_target_test(
            extension,
            lambda: self.execute_content_script(
                extension,
                "document.querySelector('iframe').contentWindow.open("
                f'"{OPENED_PAGE}#new-win-from-window-open-subframe", "_blank", "toolbar=0"); true;'),
            source_tab_id=source_tab_id,
            source_frame_id=subframe_id,
            url=f'{OPENED_PAGE}#new-win-from-window-open-subframe')

        self.browser.close_target(tab1)

        extension.unload()

    def test_02_window_open_close_from_browserAction_popup(self):
        self.check_window_open_close_from_browser_action_popup(BACKGROUND)
