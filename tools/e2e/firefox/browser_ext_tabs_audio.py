"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_audio.js.

The add-on's code is Firefox's, but for the copy of the muted tab, which it makes
with tabs.duplicate(): Firefox's test copies the tab as the user does, and such a
copy isn't muted here.

toggleMuteAudio() is the user's own: "Mute site" in the menu of the silent tab,
which has no sound icon to click, and later a click on the other tab's icon. The
menu doesn't unmute a tab that an extension has muted. So that the menu has a
site to mute, the tabs are at example.com and example.org, not at about:blank."""

from extension_test_utils import JS
from firefox.head_tabs import TabsTest
from harness import wait_for

ALLOW = 1  # ContentSetting value in Preferences.


class TabsAudioTest(TabsTest):
    # A fake audio output: a tab that plays still turns audible.
    browser_args = (*TabsTest.browser_args, '--disable-audio-output')
    prefs = {'profile': {'default_content_setting_values': {'autoplay': ALLOW}}}

    def tab_view(self, index):
        """The tab strip's tab at `index`, once it has its three tabs."""
        def tab():
            tabs = sorted((view for view in self.browser.views('Tab') if view.visible),
                          key=lambda view: view.bounds['x'])
            return tabs[index] if len(tabs) == 3 else None
        return self.browser.wait_settled(tab, what=f'tab {index} of three')

    def mute_site(self, index):
        self.browser.click_view(self.tab_view(index), button=3)
        item = wait_for(lambda: next((item for menu in self.browser.menus() for group in menu
                                      for item in group if item['Title'] == 'Mute site'), None),
                        what='"Mute site"')
        self.browser.click_view(item)
        wait_for(lambda: not self.browser.menus(), what='the menu to close')

    def click_sound_icon(self, index):
        tab = self.tab_view(index).bounds

        def icon():
            return next((view for view in self.browser.views('AlertIndicatorButton')
                         if view.visible
                         and tab['x'] < view.center[0] < tab['x'] + tab['width']), None)
        self.browser.click_view(self.browser.wait_settled(icon, what="the tab's sound icon"))

    def test_01_audio(self):
        tab1 = self.open_foreground_tab('http://example.com/')
        tab2 = self.open_foreground_tab('http://example.org/')
        self.select_tab(tab1)

        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
            },
            background=JS('''async function background() {
    function promiseUpdated(tabId, attr) {
      return new Promise(resolve => {
        let onUpdated = (tabId_, changeInfo, tab) => {
          if (tabId == tabId_ && attr in changeInfo) {
            browser.tabs.onUpdated.removeListener(onUpdated);

            resolve({ changeInfo, tab });
          }
        };
        browser.tabs.onUpdated.addListener(onUpdated);
      });
    }

    let deferred = {};
    browser.test.onMessage.addListener((message, tabId, result) => {
      if (message == "change-tab-done" && deferred[tabId]) {
        deferred[tabId].resolve(result);
      }
    });

    function changeTab(tabId, attr, on) {
      return new Promise((resolve, reject) => {
        deferred[tabId] = { resolve, reject };
        browser.test.sendMessage("change-tab", tabId, attr, on);
      });
    }

    try {
      let tabs = await browser.tabs.query({ lastFocusedWindow: true });
      browser.test.assertEq(tabs.length, 3, "We have three tabs");

      for (let tab of tabs) {
        // Note: We want to check that these are actual boolean values, not
        // just that they evaluate as false.
        browser.test.assertEq(false, tab.mutedInfo.muted, "Tab is not muted");
        browser.test.assertEq(
          undefined,
          tab.mutedInfo.reason,
          "Tab has no muted info reason"
        );
        browser.test.assertEq(false, tab.audible, "Tab is not audible");
      }

      let windowId = tabs[0].windowId;
      let tabIds = [tabs[1].id, tabs[2].id];

      browser.test.log(
        "Test initial queries for muted and audible return no tabs"
      );
      let silent = await browser.tabs.query({ windowId, audible: false });
      let audible = await browser.tabs.query({ windowId, audible: true });
      let muted = await browser.tabs.query({ windowId, muted: true });
      let nonMuted = await browser.tabs.query({ windowId, muted: false });

      browser.test.assertEq(3, silent.length, "Three silent tabs");
      browser.test.assertEq(0, audible.length, "No audible tabs");

      browser.test.assertEq(0, muted.length, "No muted tabs");
      browser.test.assertEq(3, nonMuted.length, "Three non-muted tabs");

      browser.test.log(
        "Toggle muted and audible externally on one tab each, and check results"
      );
      [muted, audible] = await Promise.all([
        promiseUpdated(tabIds[0], "mutedInfo"),
        promiseUpdated(tabIds[1], "audible"),
        changeTab(tabIds[0], "muted", true),
        changeTab(tabIds[1], "audible", true),
      ]);

      for (let obj of [muted.changeInfo, muted.tab]) {
        browser.test.assertEq(true, obj.mutedInfo.muted, "Tab is muted");
        browser.test.assertEq(
          "user",
          obj.mutedInfo.reason,
          "Tab was muted by the user"
        );
      }

      browser.test.assertEq(
        true,
        audible.changeInfo.audible,
        "Tab audible state changed"
      );
      browser.test.assertEq(true, audible.tab.audible, "Tab is audible");

      browser.test.log(
        "Re-check queries. Expect one audible and one muted tab"
      );
      silent = await browser.tabs.query({ windowId, audible: false });
      audible = await browser.tabs.query({ windowId, audible: true });
      muted = await browser.tabs.query({ windowId, muted: true });
      nonMuted = await browser.tabs.query({ windowId, muted: false });

      browser.test.assertEq(2, silent.length, "Two silent tabs");
      browser.test.assertEq(1, audible.length, "One audible tab");

      browser.test.assertEq(1, muted.length, "One muted tab");
      browser.test.assertEq(2, nonMuted.length, "Two non-muted tabs");

      browser.test.assertEq(true, muted[0].mutedInfo.muted, "Tab is muted");
      browser.test.assertEq(
        "user",
        muted[0].mutedInfo.reason,
        "Tab was muted by the user"
      );

      browser.test.assertEq(true, audible[0].audible, "Tab is audible");

      browser.test.log(
        "Toggle muted internally on two tabs, and check results"
      );
      [nonMuted, muted] = await Promise.all([
        promiseUpdated(tabIds[0], "mutedInfo"),
        promiseUpdated(tabIds[1], "mutedInfo"),
        browser.tabs.update(tabIds[0], { muted: false }),
        browser.tabs.update(tabIds[1], { muted: true }),
      ]);

      for (let obj of [nonMuted.changeInfo, nonMuted.tab]) {
        browser.test.assertEq(false, obj.mutedInfo.muted, "Tab is not muted");
      }
      for (let obj of [muted.changeInfo, muted.tab]) {
        browser.test.assertEq(true, obj.mutedInfo.muted, "Tab is muted");
      }

      for (let obj of [
        nonMuted.changeInfo,
        nonMuted.tab,
        muted.changeInfo,
        muted.tab,
      ]) {
        browser.test.assertEq(
          "extension",
          obj.mutedInfo.reason,
          "Mute state changed by extension"
        );

        browser.test.assertEq(
          browser.runtime.id,
          obj.mutedInfo.extensionId,
          "Mute state changed by extension"
        );
      }

      browser.test.log("Test that mutedInfo is preserved by tabs.duplicate");
      let tab = await browser.tabs.duplicate(tabIds[1]);

      browser.test.assertEq(true, tab.mutedInfo.muted, "Tab is muted");

      browser.test.assertEq(
        "extension",
        tab.mutedInfo.reason,
        "Mute state changed by extension"
      );

      browser.test.assertEq(
        browser.runtime.id,
        tab.mutedInfo.extensionId,
        "Mute state changed by extension"
      );

      browser.test.log("Unmute externally, and check results");
      [nonMuted] = await Promise.all([
        promiseUpdated(tabIds[1], "mutedInfo"),
        changeTab(tabIds[1], "muted", false),
        browser.tabs.remove(tab.id),
      ]);

      for (let obj of [nonMuted.changeInfo, nonMuted.tab]) {
        browser.test.assertEq(false, obj.mutedInfo.muted, "Tab is not muted");
        browser.test.assertEq(
          "user",
          obj.mutedInfo.reason,
          "Mute state changed by user"
        );
      }

      browser.test.notifyPass("tab-audio");
    } catch (e) {
      browser.test.fail(`${e} :: ${e.stack}`);
      browser.test.notifyFail("tab-audio");
    }
  }'''))

        # The steps come in the test's order: (attribute, on) with what the user
        # does.
        steps = {
            ('muted', True): lambda: self.mute_site(1),
            ('audible', True): lambda: tab2.eval('''(() => {
                const context = new AudioContext();
                const oscillator = context.createOscillator();
                oscillator.connect(context.destination);
                oscillator.start();
            })()'''),
            ('muted', False): lambda: self.click_sound_icon(2),
        }

        def change_tab(tab_id, attribute, on):
            steps[attribute, on]()
            extension.send_message('change-tab-done', tab_id)

        extension.on_message('change-tab', change_tab)
        extension.startup()
        extension.await_finish('tab-audio', 60)
        extension.unload()
