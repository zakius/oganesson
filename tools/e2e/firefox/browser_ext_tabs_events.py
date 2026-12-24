"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_events.js.

The add-ons' code is Firefox's, as it is.

Firefox's monitor add-on, which fails when it sees a private tab, runs during
the first test, the only one with private windows, and not during the others.

Left out: testTabEventsSize, which Firefox skips; testLastTabRemoval, whose
pref keeps a window open without its last tab; and in test_tabs_event_page the
state of Gecko's persistent listeners (assertPersistentListeners())."""

from extension_test_utils import EVENT_PAGE_ARGS, JS
from firefox import head
from firefox.head_tabs import TabsTest
from harness import Page, wait_for


class TabsEventsTest(TabsTest):
    browser_args = (*TabsTest.browser_args, *EVENT_PAGE_ARGS)

    def test_01_tab_events_incognito_monitored(self):
        monitor = head.start_incognito_monitor_extension(self)
        self.run_background(permissions=['tabs'], finish='tabs-events',
                            incognito_override='spanning', background=JS('''async function background() {
    let incognito = true;
    let events = [];
    let eventPromise;
    let checkEvents = () => {
      if (eventPromise && events.length >= eventPromise.names.length) {
        eventPromise.resolve();
      }
    };

    browser.tabs.onCreated.addListener(tab => {
      events.push({ type: "onCreated", tab });
      checkEvents();
    });

    browser.tabs.onAttached.addListener((tabId, info) => {
      events.push(Object.assign({ type: "onAttached", tabId }, info));
      checkEvents();
    });

    browser.tabs.onDetached.addListener((tabId, info) => {
      events.push(Object.assign({ type: "onDetached", tabId }, info));
      checkEvents();
    });

    browser.tabs.onRemoved.addListener((tabId, info) => {
      events.push(Object.assign({ type: "onRemoved", tabId }, info));
      checkEvents();
    });

    browser.tabs.onMoved.addListener((tabId, info) => {
      events.push(Object.assign({ type: "onMoved", tabId }, info));
      checkEvents();
    });

    async function expectEvents(names) {
      browser.test.log(`Expecting events: ${names.join(", ")}`);

      await new Promise(resolve => {
        eventPromise = { names, resolve };
        checkEvents();
      });

      browser.test.assertEq(
        names.length,
        events.length,
        "Got expected number of events"
      );
      for (let [i, name] of names.entries()) {
        browser.test.assertEq(
          name,
          i in events && events[i].type,
          `Got expected ${name} event`
        );
      }
      return events.splice(0);
    }

    try {
      let firstWindow = await browser.windows.create({
        url: "about:blank",
        incognito,
      });
      let otherWindow = await browser.windows.create({
        url: "about:blank",
        incognito,
      });

      let windowId = firstWindow.id;
      let otherWindowId = otherWindow.id;

      // Wait for a tab in each window
      await expectEvents(["onCreated", "onCreated"]);
      let initialTab = (
        await browser.tabs.query({
          active: true,
          windowId: otherWindowId,
        })
      )[0];

      browser.test.log("Create tab in window 1");
      let tab = await browser.tabs.create({
        windowId,
        index: 0,
        url: "about:blank",
      });
      let oldIndex = tab.index;
      browser.test.assertEq(0, oldIndex, "Tab has the expected index");
      browser.test.assertEq(tab.incognito, incognito, "Tab is incognito");

      let [created] = await expectEvents(["onCreated"]);
      browser.test.assertEq(tab.id, created.tab.id, "Got expected tab ID");
      browser.test.assertEq(
        oldIndex,
        created.tab.index,
        "Got expected tab index"
      );

      browser.test.log("Move tab to window 2");
      await browser.tabs.move([tab.id], { windowId: otherWindowId, index: 0 });

      let [detached, attached] = await expectEvents([
        "onDetached",
        "onAttached",
      ]);
      browser.test.assertEq(
        tab.id,
        detached.tabId,
        "Expected onDetached tab ID"
      );
      browser.test.assertEq(
        oldIndex,
        detached.oldPosition,
        "Expected old index"
      );
      browser.test.assertEq(
        windowId,
        detached.oldWindowId,
        "Expected old window ID"
      );

      browser.test.assertEq(
        tab.id,
        attached.tabId,
        "Expected onAttached tab ID"
      );
      browser.test.assertEq(0, attached.newPosition, "Expected new index");
      browser.test.assertEq(
        otherWindowId,
        attached.newWindowId,
        "Expected new window ID"
      );

      browser.test.log("Move tab within the same window");
      let [moved] = await browser.tabs.move([tab.id], { index: 1 });
      browser.test.assertEq(1, moved.index, "Expected new index");

      [moved] = await expectEvents(["onMoved"]);
      browser.test.assertEq(tab.id, moved.tabId, "Expected tab ID");
      browser.test.assertEq(0, moved.fromIndex, "Expected old index");
      browser.test.assertEq(1, moved.toIndex, "Expected new index");
      browser.test.assertEq(
        otherWindowId,
        moved.windowId,
        "Expected window ID"
      );

      browser.test.log("Remove tab");
      await browser.tabs.remove(tab.id);
      let [removed] = await expectEvents(["onRemoved"]);

      browser.test.assertEq(
        tab.id,
        removed.tabId,
        "Expected removed tab ID for tabs.remove"
      );
      browser.test.assertEq(
        otherWindowId,
        removed.windowId,
        "Expected removed tab window ID"
      );
      // Note: We want to test for the actual boolean value false here.
      browser.test.assertEq(
        false,
        removed.isWindowClosing,
        "Expected isWindowClosing value"
      );

      browser.test.log("Close second window");
      await browser.windows.remove(otherWindowId);
      [removed] = await expectEvents(["onRemoved"]);
      browser.test.assertEq(
        initialTab.id,
        removed.tabId,
        "Expected removed tab ID for windows.remove"
      );
      browser.test.assertEq(
        otherWindowId,
        removed.windowId,
        "Expected removed tab window ID"
      );
      browser.test.assertEq(
        true,
        removed.isWindowClosing,
        "Expected isWindowClosing value"
      );

      browser.test.log("Create additional tab in window 1");
      tab = await browser.tabs.create({ windowId, url: "about:blank" });
      await expectEvents(["onCreated"]);
      browser.test.assertEq(tab.incognito, incognito, "Tab is incognito");

      browser.test.log("Create a new window, adopting the new tab");
      // We have to explicitly wait for the event here, since its timing is
      // not predictable.
      let promiseAttached = new Promise(resolve => {
        browser.tabs.onAttached.addListener(function listener() {
          browser.tabs.onAttached.removeListener(listener);
          resolve();
        });
      });

      let [window] = await Promise.all([
        browser.windows.create({ tabId: tab.id, incognito }),
        promiseAttached,
      ]);

      [detached, attached] = await expectEvents(["onDetached", "onAttached"]);

      browser.test.assertEq(
        tab.id,
        detached.tabId,
        "Expected onDetached tab ID"
      );
      browser.test.assertEq(
        1,
        detached.oldPosition,
        "Expected onDetached old index"
      );
      browser.test.assertEq(
        windowId,
        detached.oldWindowId,
        "Expected onDetached old window ID"
      );

      browser.test.assertEq(
        tab.id,
        attached.tabId,
        "Expected onAttached tab ID"
      );
      browser.test.assertEq(
        0,
        attached.newPosition,
        "Expected onAttached new index"
      );
      browser.test.assertEq(
        window.id,
        attached.newWindowId,
        "Expected onAttached new window id"
      );

      browser.test.log(
        "Close the new window by moving the tab into former window"
      );
      await browser.tabs.move(tab.id, { index: 1, windowId });
      [detached, attached] = await expectEvents(["onDetached", "onAttached"]);

      browser.test.assertEq(
        tab.id,
        detached.tabId,
        "Expected onDetached tab ID"
      );
      browser.test.assertEq(
        0,
        detached.oldPosition,
        "Expected onDetached old index"
      );
      browser.test.assertEq(
        window.id,
        detached.oldWindowId,
        "Expected onDetached old window ID"
      );

      browser.test.assertEq(
        tab.id,
        attached.tabId,
        "Expected onAttached tab ID"
      );
      browser.test.assertEq(
        1,
        attached.newPosition,
        "Expected onAttached new index"
      );
      browser.test.assertEq(
        windowId,
        attached.newWindowId,
        "Expected onAttached new window id"
      );
      browser.test.assertEq(tab.incognito, incognito, "Tab is incognito");

      browser.test.log("Remove the tab");
      await browser.tabs.remove(tab.id);
      browser.windows.remove(windowId);

      browser.test.notifyPass("tabs-events");
    } catch (e) {
      browser.test.fail(`${e} :: ${e.stack}`);
      browser.test.notifyFail("tabs-events");
    }
  }'''))
        monitor.unload()

    def test_02_testTabRemovalEvent(self):
        self.run_background(permissions=['tabs'], finish='tabs-events', background=JS('''async function background() {
    let events = [];

    function awaitLoad(tabId) {
      return new Promise(resolve => {
        browser.tabs.onUpdated.addListener(function listener(tabId_, changed) {
          if (tabId == tabId_ && changed.status == "complete") {
            browser.tabs.onUpdated.removeListener(listener);
            resolve();
          }
        });
      });
    }

    chrome.tabs.onRemoved.addListener(tabId => {
      browser.test.assertEq(
        0,
        events.length,
        "No events recorded before onRemoved."
      );
      events.push("onRemoved");
      browser.test.log(
        "Make sure the removed tab is not available in the tabs.query callback."
      );
      chrome.tabs.query({}, tabs => {
        for (let tab of tabs) {
          browser.test.assertTrue(
            tab.id != tabId,
            "Tab query should not include removed tabId"
          );
        }
      });
    });

    try {
      let url =
        "https://example.com/browser/browser/components/extensions/test/browser/context.html";
      let tab = await browser.tabs.create({ url: url });
      await awaitLoad(tab.id);

      chrome.tabs.onActivated.addListener(() => {
        browser.test.assertEq(
          1,
          events.length,
          "One event recorded before onActivated."
        );
        events.push("onActivated");
        browser.test.assertEq(
          "onRemoved",
          events[0],
          "onRemoved fired before onActivated."
        );
        browser.test.notifyPass("tabs-events");
      });

      await browser.tabs.remove(tab.id);
    } catch (e) {
      browser.test.fail(`${e} :: ${e.stack}`);
      browser.test.notifyFail("tabs-events");
    }
  }'''))

    def test_03_testTabCreateRelated(self):
        extension = self.load_extension(
            manifest={'permissions': ['tabs']},
            background=JS('''async function background() {
    let created;
    browser.tabs.onCreated.addListener(tab => {
      browser.test.log(`tabs.onCreated, index=${tab.index}`);
      browser.test.assertEq(1, tab.index, "expecting tab index of 1");
      created = tab.id;
    });
    browser.tabs.onMoved.addListener((id, info) => {
      browser.test.log(
        `tabs.onMoved, from ${info.fromIndex} to ${info.toIndex}`
      );
      browser.test.fail("tabMoved was received");
    });
    browser.tabs.onRemoved.addListener(tabId => {
      browser.test.assertEq(created, tabId, "removed id same as created");
      browser.test.sendMessage("tabRemoved");
    });
  }'''))

        # Create a *opener* tab page which has a link to "example.com". It is
        # the first tab, as after Firefox's moveTabToStart().
        opener_tab = self.only_tab()
        self.load_url(opener_tab, f'https://example.com{head.DIR}file_dummy.html')

        extension.startup()

        self.browser.click_element(opener_tab, '#link_to_example_com', button=2)
        open_tab = Page(wait_for(
            lambda: next((target for target in self.browser.targets()
                          if target['url'] == 'https://example.com/#linkclick'), None),
            what='the middle click to open the site at the correct url'))
        self.browser.close_target(open_tab)

        extension.await_message('tabRemoved')
        extension.unload()

    def test_04_testTabActivationEvent(self):
        self.run_background(permissions=['tabs'], finish='tabs-events', background=JS('''async function background() {
    function makeExpectable() {
      let expectation = null,
        resolver = null;
      const expectable = param => {
        if (expectation === null) {
          browser.test.fail("unexpected call to expectable");
        } else {
          try {
            resolver(expectation(param));
          } catch (e) {
            resolver(Promise.reject(e));
          } finally {
            expectation = null;
          }
        }
      };
      expectable.expect = e => {
        expectation = e;
        return new Promise(r => {
          resolver = r;
        });
      };
      return expectable;
    }
    try {
      const listener = makeExpectable();
      browser.tabs.onActivated.addListener(listener);

      const [
        ,
        {
          tabs: [tab1],
        },
      ] = await Promise.all([
        listener.expect(info => {
          browser.test.assertEq(
            undefined,
            info.previousTabId,
            "previousTabId should not be defined when window is first opened"
          );
        }),
        browser.windows.create({ url: "about:blank" }),
      ]);
      const [, tab2] = await Promise.all([
        listener.expect(info => {
          browser.test.assertEq(
            tab1.id,
            info.previousTabId,
            "Got expected previousTabId"
          );
        }),
        browser.tabs.create({ url: "about:blank" }),
      ]);

      await Promise.all([
        listener.expect(info => {
          browser.test.assertEq(tab1.id, info.tabId, "Got expected tabId");
          browser.test.assertEq(
            tab2.id,
            info.previousTabId,
            "Got expected previousTabId"
          );
        }),
        browser.tabs.update(tab1.id, { active: true }),
      ]);

      await Promise.all([
        listener.expect(info => {
          browser.test.assertEq(tab2.id, info.tabId, "Got expected tabId");
          browser.test.assertEq(
            undefined,
            info.previousTabId,
            "previousTabId should not be defined when previous tab was closed"
          );
        }),
        browser.tabs.remove(tab1.id),
      ]);

      await browser.tabs.remove(tab2.id);

      browser.test.notifyPass("tabs-events");
    } catch (e) {
      browser.test.fail(`${e} :: ${e.stack}`);
      browser.test.notifyFail("tabs-events");
    }
  }'''))

    def test_05_tabs_event_page(self):
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'eventpage@tabs'}},
                'permissions': ['tabs'],
                'background': {'persistent': False},
            },
            background=JS('''function background() {
      const EVENTS = [
        "onActivated",
        "onAttached",
        "onDetached",
        "onRemoved",
        "onMoved",
        "onHighlighted",
        "onUpdated",
      ];
      browser.tabs.onCreated.addListener(() => {
        browser.test.sendMessage("onCreated");
      });
      for (let event of EVENTS) {
        browser.tabs[event].addListener(() => {});
      }
      browser.test.sendMessage("ready");
    }'''))

        extension.startup()
        extension.await_message('ready')

        # test events waken background
        extension.terminate_background()

        window = head.open_new_browser_window(self)

        extension.await_message('ready')
        # persistent event woke background
        extension.await_message('onCreated')
        head.close_window(self, window)

        extension.unload()
