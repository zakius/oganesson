"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_devtools_panel.js.

Left out: Firefox's switch in about:config for an add-on's devtools page
(devtools.webextensions.<id>.enabled), which Chromium has no form of; the third
cycle of test_devtools_page_panels_create runs in a toolbox opened anew instead.
The panel frame's aria-label and Gecko's isUnderHiddenEmbedderElement are its
own toolbox's. That a panel hides, shows and loads again when the toolbox is
docked elsewhere is how Gecko moves a frame; the panel keeps its page in
Chromium, which is checked."""

import json

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_devtools
from harness import Page, wait_for

THEME_DEVTOOLS_PAGE = '''async function devtools_page(createPanel) {
  if (createPanel) {
    await browser.devtools.panels.create(
      "Test Panel Theme",
      "fake-icon.png",
      "devtools_panel.html"
    );
  }

  browser.devtools.panels.onThemeChanged.addListener(themeName => {
    browser.test.sendMessage("devtools_theme_changed_page", themeName);
    browser.test.sendMessage(
      "current_theme_page",
      browser.devtools.panels.themeName
    );
  });

  browser.test.sendMessage(
    "initial_theme_page",
    browser.devtools.panels.themeName
  );
}'''

THEME_DEVTOOLS_PANEL = JS('''async function devtools_panel() {
  browser.devtools.panels.onThemeChanged.addListener(themeName => {
    browser.test.sendMessage("devtools_theme_changed_panel", themeName);
    browser.test.sendMessage(
      "current_theme_panel",
      browser.devtools.panels.themeName
    );
  });

  browser.test.sendMessage(
    "initial_theme_panel",
    browser.devtools.panels.themeName
  );
}''')


class DevToolsPanelTest(FirefoxTest):
    hosts = ('mochi.test',)
    routes = head_devtools.ROUTES

    def get_panel_id(self, toolbox, extension):
        """toolbox.getAdditionalTools()[0].id, the add-on's only panel."""
        panels = toolbox.extension_panels(extension)
        self.assertEqual(len(panels), 1,
                         'Got the expected number of toolbox specific panel registered.')
        return panels[0]

    def check_theme_switching(self, toolbox, extension, locations):
        """testThemeSwitching()."""
        for new_theme in ('dark', 'light'):
            toolbox.switch_theme(new_theme)
            for location in locations:
                self.is_(extension.await_message(f'devtools_theme_changed_{location}'), new_theme,
                         f'The onThemeChanged event listener fired for the {location}.')
                self.is_(extension.await_message(f'current_theme_{location}'), new_theme,
                         f'The current theme is reported as expected for the {location}.')

    def check_theme_name(self, test_with_panel):
        """test_theme_name()."""
        tab = self.open_tab('http://mochi.test:8888/')
        files = {
            'devtools_page.html': head_devtools.create_page('devtools_page.js'),
            'devtools_page.js': JS(THEME_DEVTOOLS_PAGE, json.dumps(test_with_panel)),
        }
        if test_with_panel:
            files['devtools_panel.js'] = THEME_DEVTOOLS_PANEL
            files['devtools_panel.html'] = head_devtools.create_page(
                'devtools_panel.js', 'Test Panel Theme')
        extension = self.load_extension(manifest={'devtools_page': 'devtools_page.html'},
                                        files=files)

        # Ensure that the initial value of the devtools theme is "light".
        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        toolbox.switch_theme('light')
        toolbox.close()

        extension.startup()
        toolbox = head_devtools.open_toolbox_for_tab(self, tab)

        self.is_(extension.await_message('initial_theme_page'), 'light',
                 'The initial theme is reported as expected.')

        if test_with_panel:
            toolbox.select(self.get_panel_id(toolbox, extension))
            self.is_(extension.await_message('initial_theme_panel'), 'light',
                     'The initial theme is reported as expected from a devtools panel.')
            self.check_theme_switching(toolbox, extension, ('page', 'panel'))
        else:
            self.check_theme_switching(toolbox, extension, ('page',))

        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)

    def test_01_devtools_page_theme(self):
        self.check_theme_name(False)

    def test_02_devtools_panel_theme(self):
        self.check_theme_name(True)

    def check_panel_show_and_hide(self, toolbox, extension, panel_id, is_first_panel_load,
                                  expected_results):
        """testPanelShowAndHide()."""
        toolbox.select(panel_id)
        devtools_page_tab_id = extension.await_message('devtools_panel_shown')['devtoolsPageTabId']

        # If the panel is loaded for the first time, we expect to also
        # receive the test messages and assert that both the page and the panel
        # have the same devtools.inspectedWindow.tabId value.
        if is_first_panel_load:
            self.is_(extension.await_message('devtools_panel_inspectedWindow_tabId'),
                     devtools_page_tab_id,
                     'Got the same devtools.inspectedWindow.tabId from devtools page and panel')

        toolbox.select(head_devtools.BLANK_PANEL)
        results = extension.await_message('devtools_panel_hidden')
        del results['devtoolsPageTabId']
        self.is_(results, expected_results,
                 'Got the expected number of created panels and shown/hidden events')

    def test_03_devtools_page_panels_create(self):
        tab = self.open_tab('http://mochi.test:8888/')

        # Extension ID includes "inspector" to verify Bug 1474379 doesn't regress.
        extension_id = f'{"x" * 80}-inspector@create-devtools-panel.test'
        extension = self.load_extension(
            use_addon_manager='temporary',
            manifest={
                'devtools_page': 'devtools_page.html',
                'browser_specific_settings': {'gecko': {'id': extension_id}},
            },
            files={
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_page.js': JS('''async function devtools_page() {
                  const result = {
                    devtoolsPageTabId: browser.devtools.inspectedWindow.tabId,
                    panelCreated: 0,
                    panelShown: 0,
                    panelHidden: 0,
                  };

                  try {
                    const panel = await browser.devtools.panels.create(
                      "Test Panel Create",
                      "fake-icon.png",
                      "devtools_panel.html"
                    );

                    result.panelCreated++;

                    panel.onShown.addListener(contentWindow => {
                      result.panelShown++;
                      browser.test.assertEq(
                        "complete",
                        contentWindow.document.readyState,
                        "Got the expected 'complete' panel document readyState"
                      );
                      browser.test.assertEq(
                        "test_panel_global",
                        contentWindow.TEST_PANEL_GLOBAL,
                        "Got the expected global in the panel contentWindow"
                      );
                      browser.test.sendMessage("devtools_panel_shown", result);
                    });

                    panel.onHidden.addListener(() => {
                      result.panelHidden++;

                      browser.test.sendMessage("devtools_panel_hidden", result);
                    });

                    browser.test.sendMessage("devtools_panel_created");
                  } catch (err) {
                    // Make the test able to fail fast when it is going to be a failure.
                    browser.test.sendMessage("devtools_panel_created");
                    throw err;
                  }
                }'''),
                'devtools_panel.html': head_devtools.create_page(
                    'devtools_panel.js', 'Test Panel Create'),
                'devtools_panel.js': JS('''function devtools_panel() {
                  // Set a property in the global and check that it is defined
                  // and accessible from the devtools_page when the panel.onShown
                  // event has been received.
                  window.TEST_PANEL_GLOBAL = "test_panel_global";

                  browser.test.sendMessage(
                    "devtools_panel_inspectedWindow_tabId",
                    browser.devtools.inspectedWindow.tabId
                  );
                }'''),
            })
        extension.startup()

        # Wait that the devtools_page has created its devtools panel and retrieve its
        # panel id.
        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools_panel_created')
        panel_id = self.get_panel_id(toolbox, extension)

        # First cycle.
        self.check_panel_show_and_hide(
            toolbox, extension, panel_id, is_first_panel_load=True,
            expected_results={'panelCreated': 1, 'panelShown': 1, 'panelHidden': 1})

        # Second cycle.
        self.check_panel_show_and_hide(
            toolbox, extension, panel_id, is_first_panel_load=False,
            expected_results={'panelCreated': 1, 'panelShown': 2, 'panelHidden': 2})

        # Go back to the extension devtools panel.
        toolbox.select(panel_id)
        extension.await_message('devtools_panel_shown')
        self.is_(toolbox.panel_title(panel_id), 'Test Panel Create',
                 'Expect the registered panel to include a non empty panelLabel property')

        toolbox.close()
        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools_panel_created')

        # After the devtools_page has loaded again.
        self.check_panel_show_and_hide(
            toolbox, extension, self.get_panel_id(toolbox, extension), is_first_panel_load=True,
            expected_results={'panelCreated': 1, 'panelShown': 1, 'panelHidden': 1})

        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)

    def test_04_devtools_close(self):
        new_win = self.browser.browser_call('Target.createTarget', url='http://mochi.test:8888/',
                                            newWindow=True)['targetId']
        tab = Page(wait_for(lambda: next((t for t in self.browser.targets() if t['id'] == new_win),
                                         None), what='the new window'))
        tab.wait_loaded('http://mochi.test:8888/')

        extension = self.load_extension(
            use_addon_manager='temporary',
            manifest={
                'devtools_page': 'devtools_page.html',
                'browser_specific_settings': {
                    'gecko': {'id': 'devtools-panel-window-close@test-extension'},
                },
            },
            files={
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_page.js': JS('''async function devtools_page() {
                  try {
                    await browser.devtools.panels.create(
                      "Test Panel Create",
                      "fake-icon.png",
                      "devtools_panel.html"
                    );

                    browser.test.sendMessage("devtools_panel_created");
                  } catch (err) {
                    // Make the test able to fail fast when it is going to be a failure.
                    browser.test.sendMessage("devtools_panel_created");
                    throw err;
                  }
                }'''),
                'devtools_panel.html': head_devtools.create_page(
                    'devtools_panel.js', 'Test Panel Create'),
                'devtools_panel.js': JS('''async function devtools_panel() {
                  browser.test.onMessage.addListener(msg => {
                    if (msg === "devtools_panel_call_window_close") {
                      window.close();
                    }
                  });

                  browser.test.sendMessage("devtools_panel_ready");
                }'''),
            })
        extension.startup()

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools_panel_created')
        toolbox.select(self.get_panel_id(toolbox, extension))
        extension.await_message('devtools_panel_ready')

        # Returns once the panel has called window.close().
        extension.send_message('devtools_panel_call_window_close')
        self.check(any(t['id'] == new_win for t in self.browser.targets()),
                   'Expect the browser window to not be closed')
        self.check(toolbox.is_open(), 'Expect the toolbox to not be closed')

        toolbox.close()
        extension.unload()
        self.browser.close_window(new_win)

    def test_05_devtools_page_panels_switch_toolbox_host(self):
        tab = self.open_tab('http://mochi.test:8888/')

        extension = self.load_extension(
            manifest={'devtools_page': 'devtools_page.html'},
            files={
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_page.js': JS('''async function devtools_page() {
                  const panel = await browser.devtools.panels.create(
                    "Test Panel Switch Host",
                    "fake-icon.png",
                    "devtools_panel.html"
                  );

                  panel.onShown.addListener(panelWindow => {
                    browser.test.sendMessage(
                      "devtools_panel_shown",
                      panelWindow.location.href
                    );
                  });

                  panel.onHidden.addListener(() => {
                    browser.test.sendMessage("devtools_panel_hidden");
                  });

                  browser.test.sendMessage("devtools_panel_created");
                }'''),
                'devtools_panel.html': head_devtools.create_page(
                    'devtools_panel.js', 'DEVTOOLS PANEL'),
                'devtools_panel.js': JS('''function devtools_panel() {
                  const hasDevToolsAPINamespace = "devtools" in browser;

                  browser.test.sendMessage("devtools_panel_loaded", {
                    hasDevToolsAPINamespace,
                    panelLoadedURL: window.location.href,
                  });
                }'''),
            })
        extension.startup()

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools_panel_created')
        toolbox.select(self.get_panel_id(toolbox, extension))

        # Wait for the panel to show and load for the first time.
        panel_shown_url = extension.await_message('devtools_panel_shown')
        loaded = extension.await_message('devtools_panel_loaded')
        self.is_(panel_shown_url, loaded['panelLoadedURL'],
                 'Got the expected panel URL on the first load')
        self.check(loaded['hasDevToolsAPINamespace'],
                   'The devtools panel has the devtools API on the first load')

        dock = 'UI.DockController.DockController.instance()'
        original_host = toolbox.eval(f'{dock}.dockSide()')
        for host in ('bottom' if original_host == 'right' else 'right', original_host):
            toolbox.eval(f'{dock}.setDockSide("{host}")')
            self.is_(toolbox.eval(f'{dock}.dockSide()'), host, 'The toolbox is docked there')
            # DevTools lists the panel at its real address.
            panel = self.browser.page(panel_shown_url.removeprefix('moz-extension:'))
            try:
                self.check(panel.eval('"devtools" in browser'),
                           'The devtools panel has the devtools API once the toolbox host '
                           'has been changed')
            finally:
                panel.close()

        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)

    def test_06_devtools_page_invalid_panel_urls(self):
        tab = self.open_tab('http://mochi.test:8888/')

        extension = self.load_extension(
            manifest={
                'devtools_page': 'devtools_page.html',
                'icons': {'32': 'icon.png'},
            },
            files={
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_page.js': JS(r'''async function devtools_page() {
                  const matchInvalidPanelURL = /must be a relative URL/;
                  const matchInvalidIconURL =
                    /be one of \[""\], or match the format "strictRelativeUrl"/;

                  // Invalid panel urls (validated by the schema wrappers, throws on invalid urls).
                  const invalid_panels = [
                    { panel: browser.runtime.getURL("panel.html"), icon: "", expectError: matchInvalidPanelURL },
                    { panel: "moz-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/panel.html",
                      icon: "", expectError: matchInvalidPanelURL },
                    {
                      panel: "about:about",
                      icon: "icon.png",
                      expectError: matchInvalidPanelURL,
                    },
                    {
                      panel: "about:addons",
                      icon: "icon.png",
                      expectError: matchInvalidPanelURL,
                    },
                    {
                      panel: "http://mochi.test:8888",
                      icon: "icon.png",
                      expectError: matchInvalidPanelURL,
                    },
                    // Invalid icon urls (validated inside the API method because of the empty icon string
                    // which have to be resolved to the default icon, reject the returned promise).
                    {
                      panel: "panel.html",
                      icon: "about:about",
                      expectError: matchInvalidIconURL,
                    },
                    {
                      panel: "panel.html",
                      icon: "http://mochi.test:8888",
                      expectError: matchInvalidIconURL,
                    },
                  ];

                  const valid_panels = [
                    { panel: "panel.html", icon: "icon.png" },
                    { panel: "./panel.html", icon: "icon.png" },
                    { panel: "/panel.html", icon: "icon.png" },
                    { panel: "/panel.html", icon: "" },
                  ];

                  let valid_panels_length = valid_panels.length;

                  const test_cases = [].concat(invalid_panels, valid_panels);

                  browser.test.onMessage.addListener(async msg => {
                    if (msg !== "start_test_panel_create") {
                      return;
                    }

                    for (let { panel, icon, expectError } of test_cases) {
                      browser.test.log(
                        `Testing devtools.panels.create for ${JSON.stringify({
                          panel,
                          icon,
                        })}`
                      );

                      if (expectError) {
                        // Verify that invalid panel urls throw.
                        browser.test.assertThrows(
                          () => browser.devtools.panels.create("Test Panel", icon, panel),
                          expectError,
                          "Got the expected rejection on creating a devtools panel with " +
                            `panel url ${panel} and icon ${icon}`
                        );
                      } else {
                        // Verify that with valid panel and icon urls the panel is created and loaded
                        // as expected.
                        try {
                          const pane = await browser.devtools.panels.create(
                            "Test Panel",
                            icon,
                            panel
                          );

                          valid_panels_length--;

                          // Wait the panel to be loaded.
                          const oncePanelLoaded = new Promise(resolve => {
                            pane.onShown.addListener(paneWin => {
                              browser.test.assertTrue(
                                paneWin.location.href.endsWith("/panel.html"),
                                `The panel has loaded the expected extension URL with ${panel}`
                              );
                              resolve();
                            });
                          });

                          // Ask the privileged code to select the last created panel.
                          browser.test.sendMessage("select-devtools-panel");
                          await oncePanelLoaded;
                          const done = valid_panels_length === 0;
                          browser.test.sendMessage("select-devtools-panel-loaded", done);
                        } catch (err) {
                          browser.test.fail(
                            "Unexpected failure on creating a devtools panel with " +
                              `panel url ${panel} and icon ${icon}`
                          );
                          throw err;
                        }
                      }
                    }

                    browser.test.sendMessage("test_invalid_devtools_panel_urls_done");
                  });

                  browser.test.sendMessage("devtools_page_ready");
                }'''),
                'panel.html': head_devtools.create_page('panel.js', 'DEVTOOLS PANEL'),
                'panel.js': '',
                'icon.png': head.png(),
                'default-icon.png': head.png(),
            })
        extension.startup()

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools_page_ready')
        extension.send_message('start_test_panel_create')

        done = False
        while not done:
            extension.await_message('select-devtools-panel')
            toolbox.select(toolbox.extension_panels(extension)[-1])
            done = extension.await_message('select-devtools-panel-loaded')

        extension.await_message('test_invalid_devtools_panel_urls_done')

        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)
