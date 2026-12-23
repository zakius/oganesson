"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_hide.js.

The add-ons' code is Firefox's, as it is. Where Firefox's test reads a tab's
`hidden` from gBrowser, the port counts the tabs that the tab strips show
(head.wait_visible_tabs()), and the add-on's own checks say which ones are
hidden. The session of 2 windows and 5 tabs, which Firefox sets through
SessionStore, is opened with the tabs and windows APIs, and the closed window
comes back with Ctrl+Shift+T.

Left out: the tests of the notice for the first hidden tab (test_doorhanger_*
and test_no_doorhanger_when_force_installed_by_policy) and the check of the
"List all tabs" button. This browser has neither, by the maintainer's decision
in dubna#44. SessionStore's "hiddenBy" value has no equal to read:
test_tabs_showhide's restored window shows that the state came back."""

import json

from extension_test_utils import JS, FirefoxTest
from firefox import head
from harness import wait_for

HTML = {'Content-Type': 'text/html'}


class TabsHideTest(FirefoxTest):
    hosts = ('example.com', 'test1.example.com', 'mochi.test')
    routes = {'/': (200, HTML, b'<!DOCTYPE html><title>index</title><p>index')}

    def in_background(self, extension, body):
        page = self.browser.extension_background(extension.id)
        try:
            return page.eval(f'(async () => {{ {body} }})()', gesture=False)
        finally:
            page.close()

    def test_01_tabs_showhide(self):
        extension = self.load_extension(
            manifest={'permissions': ['tabs', 'tabHide']},
            use_addon_manager='temporary',
            background=JS('''async function background() {
    browser.test.onMessage.addListener(async msg => {
      switch (msg) {
        case "hideall": {
          let tabs = await browser.tabs.query({ hidden: false });
          browser.test.assertEq(tabs.length, 5, "got 5 tabs");
          let ids = tabs.map(tab => tab.id);
          browser.test.log(`working with ids ${JSON.stringify(ids)}`);

          let hidden = await browser.tabs.hide(ids);
          browser.test.assertEq(hidden.length, 3, "hid 3 tabs");
          tabs = await browser.tabs.query({ hidden: true });
          ids = tabs.map(tab => tab.id);
          browser.test.assertEq(
            JSON.stringify(hidden.sort()),
            JSON.stringify(ids.sort()),
            "hidden tabIds match"
          );

          browser.test.sendMessage("hidden", { hidden });
          break;
        }
        case "showall": {
          let tabs = await browser.tabs.query({ hidden: true });
          for (let tab of tabs) {
            browser.test.assertTrue(tab.hidden, "tab is hidden");
          }
          let ids = tabs.map(tab => tab.id);
          browser.tabs.show(ids);
          browser.test.sendMessage("shown");
          break;
        }
      }
    });
  }'''))
        extension.startup()

        # Set up a test session with 2 windows and 5 tabs, the first tab of
        # each window active.
        other = self.in_background(extension, '''
            await browser.tabs.create({ url: "http://example.com/", active: false });
            await browser.tabs.create({ url: "http://mochi.test:8888/", active: false });
            const { id } = await browser.windows.create({ url: "http://example.com/" });
            await browser.tabs.create(
              { windowId: id, url: "http://test1.example.com/", active: false });
            return id;''')
        loaded = '''
            const tabs = await browser.tabs.query({});
            return tabs.length === 5 && tabs.every(tab => tab.status === "complete");'''
        wait_for(lambda: self.in_background(extension, loaded), what='5 loaded tabs')

        # The active tab in each window cannot be hidden, so the result will
        # be 3 hidden tabs.
        extension.send_message('hideall')
        extension.await_message('hidden')
        head.wait_visible_tabs(self, 2)
        hidden = '''
            const tabs = await browser.tabs.query({});
            return tabs.map(tab => [tab.index > 0, tab.hidden]);'''
        for not_first, is_hidden in self.in_background(extension, hidden):
            self.is_(is_hidden, not_first, 'tab hidden value is correct')

        # Close the other window then restore it to test that the tabs are
        # restored with proper hidden state.
        self.in_background(extension, f'await browser.windows.remove({json.dumps(other)});')
        head.wait_visible_tabs(self, 1)
        self.browser.key('ctrl+shift+t')
        wait_for(lambda: len(self.in_background(extension, hidden)) == 5,
                 what='the restored window')
        head.wait_visible_tabs(self, 2)
        for not_first, is_hidden in self.in_background(extension, hidden):
            self.is_(is_hidden, not_first, 'tab hidden value is correct')

        # Showall will unhide any remaining hidden tabs.
        extension.send_message('showall')
        extension.await_message('shown')
        head.wait_visible_tabs(self, 5)

        # Close the second window, and the first one's tabs.
        self.in_background(extension, '''
            const tabs = await browser.tabs.query({});
            await browser.tabs.remove(tabs.filter(tab =>
              tab.index > 0 || tab.windowId !== tabs[0].windowId).map(tab => tab.id));''')
        extension.unload()

    def test_02_tabs_shutdown(self):
        """Any hidden tabs are shown when a tabHide extension is shut down,
        and the tabs.onUpdated listener gets called with hidden state
        changes."""
        tabs = [self.open_tab('http://example.com/'), self.open_tab('http://mochi.test:8888/')]

        extension = self.load_extension(
            manifest={'permissions': ['tabs', 'tabHide']},
            use_addon_manager='temporary',
            background=JS('''async function background() {
    let tabs = await browser.tabs.query({ url: "http://example.com/" });
    let testTab = tabs[0];

    browser.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
      if ("hidden" in changeInfo) {
        browser.test.assertEq(tabId, testTab.id, "correct tab was hidden");
        browser.test.assertTrue(changeInfo.hidden, "tab is hidden");
        browser.test.assertEq(tab.url, testTab.url, "tab has correct URL");
        browser.test.sendMessage("changeInfo");
      }
    });

    let hidden = await browser.tabs.hide(testTab.id);
    browser.test.assertEq(hidden[0], testTab.id, "tab was hidden");
    tabs = await browser.tabs.query({ hidden: true });
    browser.test.assertEq(tabs[0].id, testTab.id, "tab was hidden");
    browser.test.sendMessage("ready");
  }'''))
        extension.startup()

        # test onUpdated
        extension.await_message('ready')
        extension.await_message('changeInfo')
        head.wait_visible_tabs(self, 2)

        extension.unload()

        # The tab is not hidden after unloading the extension.
        head.wait_visible_tabs(self, 3)
        for tab in tabs:
            self.browser.close_target(tab)
