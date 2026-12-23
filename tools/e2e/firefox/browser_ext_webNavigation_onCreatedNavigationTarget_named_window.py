"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_webNavigation_onCreatedNavigationTarget_named_window.js.

The add-on's code is Firefox's, as it is. The add-on closes the named window
that the first window.open() made, so the second one makes a new window under
the name again, as in Firefox."""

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


class WebNavigationOnCreatedNavigationTargetNamedWindowTest(
        head_webNavigation.CreatedNavigationTargetTest):

    def test_01_window_open_in_named_win(self):
        tab1 = self.open_tab(SOURCE_PAGE)

        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'permissions': ['webNavigation', 'tabs', '<all_urls>'],
            })

        extension.startup()

        expected_source_tab = extension.await_message('expectedSourceTab')
        source_tab_id = expected_source_tab['sourceTabId']

        # open a url in a new named window from a window.open call
        self.run_created_navigation_target_test(
            extension,
            lambda: self.execute_content_script(
                extension,
                f'window.open("{OPENED_PAGE}#new-named-window-open", "TestWinName"); true;'),
            source_tab_id=source_tab_id,
            source_frame_id=0,
            url=f'{OPENED_PAGE}#new-named-window-open')

        # open a url in an existent named window from a window.open call
        self.run_created_navigation_target_test(
            extension,
            lambda: self.execute_content_script(
                extension,
                f'window.open("{OPENED_PAGE}#existent-named-window-open", "TestWinName"); true;'),
            source_tab_id=source_tab_id,
            source_frame_id=0,
            url=f'{OPENED_PAGE}#existent-named-window-open')

        self.browser.close_target(tab1)

        extension.unload()
