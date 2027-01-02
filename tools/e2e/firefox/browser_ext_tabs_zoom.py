"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_zoom.js.

The add-on's code is Firefox's, but for these. A new zoom reaches every tab of
the site at once here, those in private windows too, and Firefox gives it to a
tab when the user goes to it; so three old zoom factors differ. An event may
come after the call's answer: checkZoom() waits for the one with the new factor.
Firefox's browser.zoom.siteSpecific pref is browserSettings.zoomSiteSpecific,
which a second add-on sets. ZoomManager's zoom of a tab is its page's
devicePixelRatio, FullZoom.enlarge() is Ctrl+=, and the global zoom is the page
zoom of chrome://settings."""

import subprocess

from extension_test_utils import JS
from firefox import head
from firefox.head_tabs import TabsTest
from harness import wait_for


class TabsZoomTest(TabsTest):

    def page_zoom(self, page, expected):
        """ZoomManager.getZoomForBrowser(), once it is `expected`: the browser
        tells the page its zoom after the API has it."""
        def zoom():
            return round(page.eval('devicePixelRatio', gesture=False), 2)
        try:
            wait_for(lambda: zoom() == expected, timeout=5)
        except AssertionError:
            pass
        return zoom()

    def set_global_zoom(self, factor):
        settings = self.open_tab('chrome://settings')
        try:
            wait_for(lambda: settings.eval('!!chrome.settingsPrivate'), what='settingsPrivate')
            settings.eval(f'chrome.settingsPrivate.setDefaultZoom({factor})')
        finally:
            self.browser.close_target(settings)

    def test_01_zoom_api(self):
        monitor = head.start_incognito_monitor_extension(self)
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
            },
            incognito_override='spanning',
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
    browser.test.onMessage.addListener((message, msg, result) => {
      if (message == "msg-done" && deferred[msg]) {
        deferred[msg].resolve(result);
      }
    });

    let _id = 0;
    function msg(...args) {
      return new Promise((resolve, reject) => {
        let id = ++_id;
        deferred[id] = { resolve, reject };
        browser.test.sendMessage("msg", id, ...args);
      });
    }

    let lastZoomEvent = {};
    let promiseZoomEvents = {};
    browser.tabs.onZoomChange.addListener(info => {
      lastZoomEvent[info.tabId] = info;
      if (promiseZoomEvents[info.tabId]) {
        promiseZoomEvents[info.tabId]();
        promiseZoomEvents[info.tabId] = null;
      }
    });

    let awaitZoom = async (tabId, newValue) => {
      let listener;

      // eslint-disable-next-line no-async-promise-executor
      await new Promise(async resolve => {
        listener = info => {
          if (info.tabId == tabId && info.newZoomFactor == newValue) {
            resolve();
          }
        };
        browser.tabs.onZoomChange.addListener(listener);

        let zoomFactor = await browser.tabs.getZoom(tabId);
        if (zoomFactor == newValue) {
          resolve();
        }
      });

      browser.tabs.onZoomChange.removeListener(listener);
    };

    let checkZoom = async (tabId, newValue, oldValue = null) => {
      // The zoom can be applied asynchronously (e.g. after a navigation), so
      // wait for the zoom change event before reading the zoom.
      while (
        oldValue != null &&
        lastZoomEvent[tabId]?.newZoomFactor != newValue
      ) {
        await new Promise(resolve => {
          promiseZoomEvents[tabId] = resolve;
        });
      }

      let [apiZoom, realZoom] = await Promise.all([
        browser.tabs.getZoom(tabId),
        msg("get-zoom", tabId, newValue),
      ]);

      browser.test.assertEq(
        newValue,
        apiZoom,
        `Got expected zoom value from API`
      );
      browser.test.assertEq(
        newValue,
        realZoom,
        `Got expected zoom value from parent`
      );

      if (oldValue != null) {
        let event = lastZoomEvent[tabId];
        lastZoomEvent[tabId] = null;
        browser.test.assertEq(
          tabId,
          event.tabId,
          `Got expected zoom event tab ID`
        );
        browser.test.assertEq(
          newValue,
          event.newZoomFactor,
          `Got expected zoom event zoom factor`
        );
        browser.test.assertEq(
          oldValue,
          event.oldZoomFactor,
          `Got expected zoom event old zoom factor`
        );

        browser.test.assertEq(
          3,
          Object.keys(event.zoomSettings).length,
          `Zoom settings should have 3 keys`
        );
        browser.test.assertEq(
          "automatic",
          event.zoomSettings.mode,
          `Mode should be "automatic"`
        );
        browser.test.assertEq(
          "per-origin",
          event.zoomSettings.scope,
          `Scope should be "per-origin"`
        );
        browser.test.assertEq(
          1,
          event.zoomSettings.defaultZoomFactor,
          `Default zoom should be 1`
        );
      }
    };

    try {
      let tabs = await browser.tabs.query({});
      browser.test.assertEq(tabs.length, 4, "We have 4 tabs");

      let tabIds = tabs.splice(1).map(tab => tab.id);
      await checkZoom(tabIds[0], 1);

      await browser.tabs.setZoom(tabIds[0], 2);
      await checkZoom(tabIds[0], 2, 1);

      let zoomSettings = await browser.tabs.getZoomSettings(tabIds[0]);
      browser.test.assertEq(
        3,
        Object.keys(zoomSettings).length,
        `Zoom settings should have 3 keys`
      );
      browser.test.assertEq(
        "automatic",
        zoomSettings.mode,
        `Mode should be "automatic"`
      );
      browser.test.assertEq(
        "per-origin",
        zoomSettings.scope,
        `Scope should be "per-origin"`
      );
      browser.test.assertEq(
        1,
        zoomSettings.defaultZoomFactor,
        `Default zoom should be 1`
      );

      browser.test.log(`Switch to tab 2`);
      await browser.tabs.update(tabIds[1], { active: true });
      await checkZoom(tabIds[1], 1);

      browser.test.log(`Navigate tab 2 to origin of tab 1`);
      browser.tabs.update(tabIds[1], { url: "http://example.com" });
      await promiseUpdated(tabIds[1], "url");
      await checkZoom(tabIds[1], 2, 1);

      browser.test.log(`Update zoom in tab 2, expect changes in both tabs`);
      await browser.tabs.setZoom(tabIds[1], 1.5);
      await checkZoom(tabIds[1], 1.5, 2);

      browser.test.log(`Switch to tab 3, expect zoom to affect private window`);
      await browser.tabs.setZoom(tabIds[2], 3);
      await checkZoom(tabIds[2], 3, 1.5);

      browser.test.log(
        `Switch to tab 1, expect asynchronous zoom change just after the switch`
      );
      await Promise.all([
        awaitZoom(tabIds[0], 1.5),
        browser.tabs.update(tabIds[0], { active: true }),
      ]);
      await checkZoom(tabIds[0], 1.5, 2);

      browser.test.log("Set zoom to 0, expect it set to 1");
      await browser.tabs.setZoom(tabIds[0], 0);
      await checkZoom(tabIds[0], 1, 1.5);

      browser.test.log("Change zoom externally, expect changes reflected");
      await msg("enlarge");
      await checkZoom(tabIds[0], 1.1, 1);

      await Promise.all([
        browser.tabs.setZoom(tabIds[0], 0),
        browser.tabs.setZoom(tabIds[1], 0),
        browser.tabs.setZoom(tabIds[2], 0),
      ]);
      await Promise.all([
        checkZoom(tabIds[0], 1, 1.1),
        checkZoom(tabIds[1], 1, 1.1),
        checkZoom(tabIds[2], 1, 1.1),
      ]);

      browser.test.log("Check that invalid zoom values throw an error");
      await browser.test.assertRejects(
        browser.tabs.setZoom(tabIds[0], 42),
        /Zoom value 42 out of range/,
        "Expected an out of range error"
      );

      browser.test.log("Disable site-specific zoom, expect correct scope");
      await msg("site-specific", false);
      zoomSettings = await browser.tabs.getZoomSettings(tabIds[0]);

      browser.test.assertEq(
        "per-tab",
        zoomSettings.scope,
        `Scope should be "per-tab"`
      );

      await msg("site-specific", null);

      browser.test.onMessage.addListener(async msg => {
        if (msg === "set-global-zoom-done") {
          zoomSettings = await browser.tabs.getZoomSettings(tabIds[0]);

          browser.test.assertEq(
            5,
            zoomSettings.defaultZoomFactor,
            `Default zoom should be 5 after being changed`
          );

          browser.test.notifyPass("tab-zoom");
        }
      });
      await msg("set-global-zoom");
    } catch (e) {
      browser.test.fail(`Error: ${e} :: ${e.stack}`);
      browser.test.notifyFail("tab-zoom");
    }
  }'''))

        settings = self.load_extension(
            manifest={'permissions': ['browserSettings']},
            background=JS('''function background() {
              const { zoomSiteSpecific } = browser.browserSettings;
              browser.test.onMessage.addListener(async value => {
                await (value === null ? zoomSiteSpecific.clear({})
                                      : zoomSiteSpecific.set({ value }));
                browser.test.sendMessage("set");
              });
            }'''))
        settings.startup()

        url = 'https://example.com/'
        tab1 = self.open_foreground_tab(url)
        tab2 = self.open_foreground_tab('http://example.org/')
        private = head.open_private_window(self)
        self.load_url(private, url)
        self.select_tab(tab1)

        # The test asks for the zoom of its three tabs in their order.
        pages, by_id = iter((tab1, tab2, private)), {}

        def on_msg(id, msg, *args):
            result = None
            if msg == 'get-zoom':
                tab_id, expected = args
                if tab_id not in by_id:
                    by_id[tab_id] = next(pages)
                result = self.page_zoom(by_id[tab_id], expected)
            elif msg == 'enlarge':
                tab1.call('Page.bringToFront')
                if self.browser.labwc:
                    self.browser.key('ctrl+equal')
                else:
                    # key() focuses the first X11 window it finds, which can
                    # be the private one. Wait for this tab's title on X11.
                    tab1.eval('document.title = "Zoom shortcut"')
                    subprocess.run(['xdotool', 'search', '--sync', '--onlyvisible', '--name',
                                    '^Zoom shortcut', 'windowfocus', '--sync', 'key', 'ctrl+equal'],
                                   env=self.browser.env(), check=True, timeout=15)
            elif msg == 'site-specific':
                settings.send_message(*args)
                settings.await_message('set')
            elif msg == 'set-global-zoom':
                self.set_global_zoom(5)
                extension.send_message('set-global-zoom-done')
            extension.send_message('msg-done', id, result)

        extension.on_message('msg', on_msg)
        extension.startup()
        extension.await_finish('tab-zoom', 60)
        extension.unload()
        settings.unload()

        self.browser.close_window(private.id)
        monitor.unload()
