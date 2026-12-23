"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_sidebarAction_context.js.

Firefox reads the label and the image of the sidebar's item in the View menu,
which this browser doesn't have: the port reads the title and the icon of the
side panel's header in the newest window, the window of the test's active tab
(head.sidebar_state()). A side panel's header shows only while it is open:
where Firefox opens the sidebar as the add-on installs, and in a new window,
the port opens it (head.show_sidebar()). Firefox reads the icon's URL, and its
images are all one image; the header has no URL, so the port gives each image
file a colour of its own (IMAGES) and reads which one the header shows.
Firefox's generic icon is an icon of none of these colours. The add-ons' code
is Firefox's, as it is.
"""

from firefox import head
from extension_test_utils import FirefoxTest
from harness import wait_for
from test_importer import png

# Each image file's colour.
IMAGES = {
    'default.png': (255, 0, 0),
    '1.png': (0, 128, 0),
    '2.png': (0, 0, 160),
    'global.png': (255, 128, 128),
    'global2.png': (160, 255, 160),
    'window.png': (64, 0, 0),
    'tab.png': (0, 96, 96),
    'window1.png': (128, 0, 128),
    'window2.png': (0, 96, 192),
    'icon.png': (192, 96, 0),
}

SIDEBAR = '''
  <!DOCTYPE html>
  <html>
  <head><meta charset="utf-8"/></head>
  <body>
  A Test Sidebar
  </body></html>
'''

BACKGROUND = r'''async function background(getTests) {
  async function checkDetails(expecting, details) {
    let title = await browser.sidebarAction.getTitle(details);
    browser.test.assertEq(
      expecting.title,
      title,
      "expected value from getTitle in " + JSON.stringify(details)
    );

    let panel = await browser.sidebarAction.getPanel(details);
    browser.test.assertEq(
      expecting.panel,
      panel,
      "expected value from getPanel in " + JSON.stringify(details)
    );
  }

  let tabs = [];
  let windows = [];
  let tests = getTests(tabs, windows);

  {
    let tabId = 0xdeadbeef;
    let calls = [
      () => browser.sidebarAction.setTitle({ tabId, title: "foo" }),
      () => browser.sidebarAction.setIcon({ tabId, path: "foo.png" }),
      () => browser.sidebarAction.setPanel({ tabId, panel: "foo.html" }),
    ];

    for (let call of calls) {
      await browser.test.assertRejects(
        new Promise(resolve => resolve(call())),
        RegExp(`Invalid tab ID: ${tabId}`),
        "Expected invalid tab ID error"
      );
    }
  }

  // Runs the next test in the `tests` array, checks the results,
  // and passes control back to the outer test scope.
  function nextTest() {
    let test = tests.shift();

    test(async (expectTab, expectWindow, expectGlobal, expectDefault) => {
      expectGlobal = { ...expectDefault, ...expectGlobal };
      expectWindow = { ...expectGlobal, ...expectWindow };
      expectTab = { ...expectWindow, ...expectTab };

      // Check that the API returns the expected values, and then
      // run the next test.
      let [{ windowId, id: tabId }] = await browser.tabs.query({
        active: true,
        currentWindow: true,
      });
      await checkDetails(expectTab, { tabId });
      await checkDetails(expectWindow, { windowId });
      await checkDetails(expectGlobal, {});

      // Check that the actual icon has the expected values, then
      // run the next test.
      browser.test.sendMessage("nextTest", expectTab, windowId, tests.length);
    });
  }

  browser.test.onMessage.addListener(msg => {
    if (msg != "runNextTest") {
      browser.test.fail("Expecting 'runNextTest' message");
    }

    nextTest();
  });

  let [{ id, windowId }] = await browser.tabs.query({
    active: true,
    currentWindow: true,
  });
  tabs.push(id);
  windows.push(windowId);

  browser.test.sendMessage("background-page-ready");
}'''

TAB_SWITCH_TESTS = r'''function (tabs) {
  let details = [
    {
      icon: browser.runtime.getURL("default.png"),
      panel: browser.runtime.getURL("default.html"),
      title: "Default Title",
    },
    { icon: browser.runtime.getURL("1.png") },
    {
      icon: browser.runtime.getURL("2.png"),
      panel: browser.runtime.getURL("2.html"),
      title: "Title 2",
    },
    {
      icon: browser.runtime.getURL("global.png"),
      panel: browser.runtime.getURL("global.html"),
      title: "Global Title",
    },
    {
      icon: browser.runtime.getURL("1.png"),
      panel: browser.runtime.getURL("2.html"),
    },
  ];

  return [
    async expect => {
      browser.test.log("Initial state, expect default properties.");

      expect(null, null, null, details[0]);
    },
    async expect => {
      browser.test.log(
        "Change the icon in the current tab. Expect default properties excluding the icon."
      );
      await browser.sidebarAction.setIcon({
        tabId: tabs[0],
        path: "1.png",
      });

      expect(details[1], null, null, details[0]);
    },
    async expect => {
      browser.test.log("Create a new tab. Expect default properties.");
      let tab = await browser.tabs.create({
        active: true,
        url: "about:blank?0",
      });
      tabs.push(tab.id);

      expect(null, null, null, details[0]);
    },
    async expect => {
      browser.test.log("Change properties. Expect new properties.");
      let tabId = tabs[1];
      await Promise.all([
        browser.sidebarAction.setIcon({ tabId, path: "2.png" }),
        browser.sidebarAction.setPanel({ tabId, panel: "2.html" }),
        browser.sidebarAction.setTitle({ tabId, title: "Title 2" }),
      ]);
      expect(details[2], null, null, details[0]);
    },
    expect => {
      browser.test.log("Navigate to a new page. Expect no changes.");

      // TODO: This listener should not be necessary, but the |tabs.update|
      // callback currently fires too early in e10s windows.
      browser.tabs.onUpdated.addListener(function listener(tabId, changed) {
        if (tabId == tabs[1] && changed.url) {
          browser.tabs.onUpdated.removeListener(listener);
          expect(details[2], null, null, details[0]);
        }
      });

      browser.tabs.update(tabs[1], { url: "about:blank?1" });
    },
    async expect => {
      browser.test.log(
        "Switch back to the first tab. Expect previously set properties."
      );
      await browser.tabs.update(tabs[0], { active: true });
      expect(details[1], null, null, details[0]);
    },
    async expect => {
      browser.test.log(
        "Change global values, expect those changes reflected."
      );
      await Promise.all([
        browser.sidebarAction.setIcon({ path: "global.png" }),
        browser.sidebarAction.setPanel({ panel: "global.html" }),
        browser.sidebarAction.setTitle({ title: "Global Title" }),
      ]);

      expect(details[1], null, details[3], details[0]);
    },
    async expect => {
      browser.test.log(
        "Switch back to tab 2. Expect former tab values, and new global values from previous step."
      );
      await browser.tabs.update(tabs[1], { active: true });

      expect(details[2], null, details[3], details[0]);
    },
    async expect => {
      browser.test.log(
        "Delete tab, switch back to tab 1. Expect previous results again."
      );
      await browser.tabs.remove(tabs[1]);
      expect(details[1], null, details[3], details[0]);
    },
    async expect => {
      browser.test.log("Create a new tab. Expect new global properties.");
      let tab = await browser.tabs.create({
        active: true,
        url: "about:blank?2",
      });
      tabs.push(tab.id);
      expect(null, null, details[3], details[0]);
    },
    async expect => {
      browser.test.log("Delete tab.");
      await browser.tabs.remove(tabs[2]);
      expect(details[1], null, details[3], details[0]);
    },
    async expect => {
      browser.test.log("Change tab panel.");
      let tabId = tabs[0];
      await browser.sidebarAction.setPanel({ tabId, panel: "2.html" });
      expect(details[4], null, details[3], details[0]);
    },
    async expect => {
      browser.test.log("Revert tab panel.");
      let tabId = tabs[0];
      await browser.sidebarAction.setPanel({ tabId, panel: null });
      expect(details[1], null, details[3], details[0]);
    },
  ];
}'''

DEFAULT_TITLE_TESTS = r'''function (tabs) {
  let details = [
    {
      title: "Foo Extension",
      panel: browser.runtime.getURL("sidebar.html"),
      icon: browser.runtime.getURL("icon.png"),
    },
    { title: "Foo Title" },
    { title: "Bar Title" },
  ];

  return [
    async expect => {
      browser.test.log("Initial state. Expect default extension title.");

      expect(null, null, null, details[0]);
    },
    async expect => {
      browser.test.log("Change the tab title. Expect new title.");
      browser.sidebarAction.setTitle({
        tabId: tabs[0],
        title: "Foo Title",
      });

      expect(details[1], null, null, details[0]);
    },
    async expect => {
      browser.test.log("Change the global title. Expect same properties.");
      browser.sidebarAction.setTitle({ title: "Bar Title" });

      expect(details[1], null, details[2], details[0]);
    },
    async expect => {
      browser.test.log("Clear the tab title. Expect new global title.");
      browser.sidebarAction.setTitle({ tabId: tabs[0], title: null });

      expect(null, null, details[2], details[0]);
    },
    async expect => {
      browser.test.log("Clear the global title. Expect default title.");
      browser.sidebarAction.setTitle({ title: null });

      expect(null, null, null, details[0]);
    },
    async expect => {
      browser.test.assertRejects(
        browser.sidebarAction.setPanel({ panel: "about:addons" }),
        /Access denied for URL about:addons/,
        "unable to set panel to about:addons"
      );

      expect(null, null, null, details[0]);
    },
  ];
}'''

PROPERTY_REMOVAL_TESTS = r'''function (tabs, windows) {
  let defaultIcon = "chrome://mozapps/skin/extensions/extensionGeneric.svg";
  let details = [
    {
      icon: browser.runtime.getURL("default.png"),
      panel: browser.runtime.getURL("default.html"),
      title: "Default Title",
    },
    {
      icon: browser.runtime.getURL("global.png"),
      panel: browser.runtime.getURL("global.html"),
      title: "global",
    },
    {
      icon: browser.runtime.getURL("window.png"),
      panel: browser.runtime.getURL("window.html"),
      title: "window",
    },
    {
      icon: browser.runtime.getURL("tab.png"),
      panel: browser.runtime.getURL("tab.html"),
      title: "tab",
    },
    { icon: defaultIcon, title: "" },
    {
      icon: browser.runtime.getURL("global2.png"),
      panel: browser.runtime.getURL("global2.html"),
      title: "global2",
    },
  ];

  return [
    async expect => {
      browser.test.log("Initial state, expect default properties.");
      expect(null, null, null, details[0]);
    },
    async expect => {
      browser.test.log("Set global values, expect the new values.");
      browser.sidebarAction.setIcon({ path: "global.png" });
      browser.sidebarAction.setPanel({ panel: "global.html" });
      browser.sidebarAction.setTitle({ title: "global" });
      expect(null, null, details[1], details[0]);
    },
    async expect => {
      browser.test.log("Set window values, expect the new values.");
      let windowId = windows[0];
      browser.sidebarAction.setIcon({ windowId, path: "window.png" });
      browser.sidebarAction.setPanel({ windowId, panel: "window.html" });
      browser.sidebarAction.setTitle({ windowId, title: "window" });
      expect(null, details[2], details[1], details[0]);
    },
    async expect => {
      browser.test.log("Set tab values, expect the new values.");
      let tabId = tabs[0];
      browser.sidebarAction.setIcon({ tabId, path: "tab.png" });
      browser.sidebarAction.setPanel({ tabId, panel: "tab.html" });
      browser.sidebarAction.setTitle({ tabId, title: "tab" });
      expect(details[3], details[2], details[1], details[0]);
    },
    async expect => {
      browser.test.log("Set empty tab values.");
      let tabId = tabs[0];
      browser.sidebarAction.setIcon({ tabId, path: "" });
      browser.sidebarAction.setPanel({ tabId, panel: "" });
      browser.sidebarAction.setTitle({ tabId, title: "" });
      expect(details[4], details[2], details[1], details[0]);
    },
    async expect => {
      browser.test.log("Remove tab values, expect window values.");
      let tabId = tabs[0];
      browser.sidebarAction.setIcon({ tabId, path: null });
      browser.sidebarAction.setPanel({ tabId, panel: null });
      browser.sidebarAction.setTitle({ tabId, title: null });
      expect(null, details[2], details[1], details[0]);
    },
    async expect => {
      browser.test.log("Remove window values, expect global values.");
      let windowId = windows[0];
      browser.sidebarAction.setIcon({ windowId, path: null });
      browser.sidebarAction.setPanel({ windowId, panel: null });
      browser.sidebarAction.setTitle({ windowId, title: null });
      expect(null, null, details[1], details[0]);
    },
    async expect => {
      browser.test.log("Change global values, expect the new values.");
      browser.sidebarAction.setIcon({ path: "global2.png" });
      browser.sidebarAction.setPanel({ panel: "global2.html" });
      browser.sidebarAction.setTitle({ title: "global2" });
      expect(null, null, details[5], details[0]);
    },
    async expect => {
      browser.test.log("Remove global values, expect defaults.");
      browser.sidebarAction.setIcon({ path: null });
      browser.sidebarAction.setPanel({ panel: null });
      browser.sidebarAction.setTitle({ title: null });
      expect(null, null, null, details[0]);
    },
  ];
}'''

MULTIPLE_WINDOWS_TESTS = r'''function (tabs, windows) {
  let details = [
    {
      icon: browser.runtime.getURL("default.png"),
      panel: browser.runtime.getURL("default.html"),
      title: "Default Title",
    },
    {
      icon: browser.runtime.getURL("window1.png"),
      panel: browser.runtime.getURL("window1.html"),
      title: "window1",
    },
    {
      icon: browser.runtime.getURL("window2.png"),
      panel: browser.runtime.getURL("window2.html"),
      title: "window2",
    },
    { title: "tab" },
  ];

  return [
    async expect => {
      browser.test.log("Initial state, expect default properties.");
      expect(null, null, null, details[0]);
    },
    async expect => {
      browser.test.log("Set window values, expect the new values.");
      let windowId = windows[0];
      browser.sidebarAction.setIcon({ windowId, path: "window1.png" });
      browser.sidebarAction.setPanel({ windowId, panel: "window1.html" });
      browser.sidebarAction.setTitle({ windowId, title: "window1" });
      expect(null, details[1], null, details[0]);
    },
    async expect => {
      browser.test.log("Create a new tab, expect window values.");
      let tab = await browser.tabs.create({ active: true });
      tabs.push(tab.id);
      expect(null, details[1], null, details[0]);
    },
    async expect => {
      browser.test.log("Set a tab title, expect it.");
      await browser.sidebarAction.setTitle({
        tabId: tabs[1],
        title: "tab",
      });
      expect(details[3], details[1], null, details[0]);
    },
    async expect => {
      browser.test.log("Open a new window, expect default values.");
      let { id } = await browser.windows.create();
      windows.push(id);
      expect(null, null, null, details[0]);
    },
    async expect => {
      browser.test.log("Set window values, expect the new values.");
      let windowId = windows[1];
      browser.sidebarAction.setIcon({ windowId, path: "window2.png" });
      browser.sidebarAction.setPanel({ windowId, panel: "window2.html" });
      browser.sidebarAction.setTitle({ windowId, title: "window2" });
      expect(null, details[2], null, details[0]);
    },
    async expect => {
      browser.test.log(
        "Move tab from old window to the new one. Tab-specific data" +
          " is preserved but inheritance is from the new window"
      );
      await browser.tabs.move(tabs[1], { windowId: windows[1], index: -1 });
      await browser.tabs.update(tabs[1], { active: true });
      expect(details[3], details[2], null, details[0]);
    },
    async expect => {
      browser.test.log("Close the initial tab of the new window.");
      let [{ id }] = await browser.tabs.query({
        windowId: windows[1],
        index: 0,
      });
      await browser.tabs.remove(id);
      expect(details[3], details[2], null, details[0]);
    },
    async expect => {
      browser.test.log(
        "Move the previous tab to a 3rd window, the 2nd one will close."
      );
      await browser.windows.create({ tabId: tabs[1] });
      expect(details[3], null, null, details[0]);
    },
    async expect => {
      browser.test.log("Close the tab, go back to the 1st window.");
      await browser.tabs.remove(tabs[1]);
      expect(null, details[1], null, details[0]);
    },
    async expect => {
      browser.test.log(
        "Assert failures for bad parameters. Expect no change"
      );

      let calls = {
        setIcon: { path: "default.png" },
        setPanel: { panel: "default.html" },
        setTitle: { title: "Default Title" },
        getPanel: {},
        getTitle: {},
      };
      for (let [method, arg] of Object.entries(calls)) {
        browser.test.assertThrows(
          () => browser.sidebarAction[method]({ ...arg, windowId: -3 }),
          /-3 is too small \(must be at least -2\)/,
          method + " with invalid windowId"
        );
        await browser.test.assertRejects(
          browser.sidebarAction[method]({
            ...arg,
            tabId: tabs[0],
            windowId: windows[0],
          }),
          /Only one of tabId and windowId can be specified/,
          method + " with both tabId and windowId"
        );
      }

      expect(null, details[1], null, details[0]);
    },
  ];
}'''


def add_on_files(pages, images):
    """The add-on's sidebar `pages` and its image files `images`."""
    return {**{name: SIDEBAR for name in pages}, **{name: png(IMAGES[name]) for name in images}}


def icon_name(url):
    """The image file of an icon's URL; Firefox's generic icon is none."""
    return url.rsplit('/', 1)[1] if url.startswith('chrome-extension://') else None


class SidebarActionContextTest(FirefoxTest):

    def check_details(self, extension, manifest, images, details):
        """checkDetails(): the sidebar shows `details`."""
        expected = {'title': details['title'] or manifest['name'],
                    'icon': icon_name(details['icon'])}
        if not head.sidebar_header(self):
            head.show_sidebar(self, extension)
        found = {}

        def read():
            found['state'] = head.sidebar_state(self, images)
            return found['state'] == expected
        try:
            wait_for(read, timeout=5, interval=0.2, what='the sidebar')
        except AssertionError:
            pass
        self.is_(found['state']['icon'], expected['icon'], 'icon URL is correct')
        self.is_(found['state']['title'], expected['title'], 'image label is correct')

    def run_tests(self, manifest, files, get_tests):
        """runTests(): the add-on runs `get_tests`'s steps, and after each
        the sidebar shows what its getters gave."""
        manifest = {'name': 'Generated extension', **manifest}
        extension = self.load_extension(manifest=manifest, files=files,
                                        background=f'({BACKGROUND})({get_tests})')
        images = {name: IMAGES[name] for name in files if name in IMAGES}
        steps = []
        extension.on_message('nextTest', lambda *args: steps.append(args))
        extension.startup()
        head.show_sidebar(self, extension)
        extension.await_message('background-page-ready')
        while True:
            extension.send_message('runNextTest')
            self.wait_reports(lambda: steps, 'the next test')
            expecting, _window_id, tests_remaining = steps.pop(0)
            self.check_details(extension, manifest, images, expecting)
            if not tests_remaining:
                break
        extension.unload()

    def test_01_tab_switch_context(self):
        self.run_tests({
            'sidebar_action': {
                'default_icon': 'default.png',
                'default_panel': '__MSG_panel__',
                'default_title': 'Default __MSG_title__',
            },
            'default_locale': 'en',
            'permissions': ['tabs'],
        }, {
            **add_on_files(('default.html', 'global.html', '2.html'),
                           ('default.png', 'global.png', '1.png', '2.png')),
            '_locales/en/messages.json': {
                'panel': {'message': 'default.html', 'description': 'Panel'},
                'title': {'message': 'Title', 'description': 'Title'},
            },
        }, TAB_SWITCH_TESTS)

    def test_02_default_title(self):
        self.run_tests({
            'name': 'Foo Extension',
            'sidebar_action': {
                'default_icon': 'icon.png',
                'default_panel': 'sidebar.html',
            },
            'permissions': ['tabs'],
        }, add_on_files(('sidebar.html',), ('icon.png',)), DEFAULT_TITLE_TESTS)

    def test_03_property_removal(self):
        self.run_tests({
            'name': 'Foo Extension',
            'sidebar_action': {
                'default_icon': 'default.png',
                'default_panel': 'default.html',
                'default_title': 'Default Title',
            },
            'permissions': ['tabs'],
        }, add_on_files(('default.html', 'global.html', 'global2.html', 'window.html', 'tab.html'),
                        ('default.png', 'global.png', 'global2.png', 'window.png', 'tab.png')),
            PROPERTY_REMOVAL_TESTS)

    def test_04_multiple_windows(self):
        self.run_tests({
            'name': 'Foo Extension',
            'sidebar_action': {
                'default_icon': 'default.png',
                'default_panel': 'default.html',
                'default_title': 'Default Title',
            },
            'permissions': ['tabs'],
        }, add_on_files(('default.html', 'window1.html', 'window2.html'),
                        ('default.png', 'window1.png', 'window2.png')), MULTIPLE_WINDOWS_TESTS)
