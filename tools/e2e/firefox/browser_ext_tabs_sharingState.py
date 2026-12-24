"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_sharingState.js.

Firefox's test writes the tab's state into gBrowser. Here the page captures:
Chromium's fake camera and microphone, and the screen, which the picker selects
by itself. So the page is on https://, which captures need, it shares the
"Screen" where Firefox's test says "Window" (Xvfb has no window that the picker
lists), and the add-on waits until all captures have stopped, which happens one
after the other. The rest of the add-on's code is Firefox's."""

from extension_test_utils import JS
from firefox.head_tabs import TabsTest

ALLOWED = {'https://example.com:443,*': {'setting': 1}}


class TabsSharingStateTest(TabsTest):
    browser_args = (*TabsTest.browser_args, '--use-fake-device-for-media-stream',
                    '--auto-select-screen-capture-source')
    prefs = {'profile': {'content_settings': {'exceptions': {
        'media_stream_camera': ALLOWED, 'media_stream_mic': ALLOWED}}}}

    def test_01_tabs_media_indicators(self):
        initial_tab = self.only_tab()
        tab = self.open_foreground_tab('https://example.com/#tab-sharing')
        tab.eval('''(async () => {
            globalThis.streams = [
              await navigator.mediaDevices.getUserMedia({ audio: true, video: true }),
              await navigator.mediaDevices.getDisplayMedia({ video: true }),
            ];
        })()''')

        # Ensure that the tab to hide is not selected (otherwise it will not be
        # hidden because it is selected).
        self.select_tab(initial_tab)

        extension = self.load_extension(
            manifest={'permissions': ['tabs', 'tabHide']},
            use_addon_manager='temporary',
            background=JS('''async function background() {
    let tabs = await browser.tabs.query({ url: "https://example.com/*" });
    let testTab = tabs[0];

    browser.test.assertEq(
      testTab.url,
      "https://example.com/#tab-sharing",
      "Got the expected tab url"
    );

    browser.test.assertFalse(testTab.active, "test tab should not be selected");

    let state = testTab.sharingState;
    browser.test.assertTrue(state.camera, "sharing camera was turned on");
    browser.test.assertTrue(state.microphone, "sharing mic was turned on");
    browser.test.assertEq(state.screen, "Screen", "sharing screen is screen");

    tabs = await browser.tabs.query({ screen: true });
    browser.test.assertEq(tabs.length, 1, "screen sharing tab was found");

    tabs = await browser.tabs.query({ screen: "Screen" });
    browser.test.assertEq(
      tabs.length,
      1,
      "screen sharing (screen) tab was found"
    );

    tabs = await browser.tabs.query({ screen: "Window" });
    browser.test.assertEq(tabs.length, 0, "screen sharing tab was not found");

    // Verify we cannot hide a sharing tab.
    let hidden = await browser.tabs.hide(testTab.id);
    browser.test.assertEq(hidden.length, 0, "unable to hide sharing tab");
    tabs = await browser.tabs.query({ hidden: true });
    browser.test.assertEq(tabs.length, 0, "unable to hide sharing tab");

    browser.tabs.onUpdated.addListener(async (tabId, changeInfo) => {
      if (testTab.id !== tabId) {
        return;
      }
      let state = changeInfo.sharingState;

      // Ignore tab update events unrelated to the sharing state.
      if (!state) {
        return;
      }

      // The port's: the page's captures stop one after the other.
      if (state.camera || state.microphone || state.screen) {
        return;
      }

      browser.test.assertFalse(state.camera, "sharing camera was turned off");
      browser.test.assertFalse(state.microphone, "sharing mic was turned off");
      browser.test.assertFalse(state.screen, "sharing screen was turned off");

      // Verify we can hide the tab once it is not shared over webRTC anymore.
      let hidden = await browser.tabs.hide(testTab.id);
      browser.test.assertEq(hidden.length, 1, "tab hidden successfully");
      tabs = await browser.tabs.query({ hidden: true });
      browser.test.assertEq(tabs.length, 1, "hidden tab found");

      browser.test.notifyPass("done");
    });
    browser.test.sendMessage("ready");
  }'''))
        extension.startup()

        # Test that onUpdated is called after the sharing state is changed.
        extension.await_message('ready')
        tab.eval('''streams.forEach(
            stream => stream.getTracks().forEach(track => track.stop()))''')

        extension.await_finish('done')
        extension.unload()
