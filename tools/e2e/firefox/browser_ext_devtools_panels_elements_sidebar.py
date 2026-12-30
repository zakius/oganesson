"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_devtools_panels_elements_sidebar.js.

Left out: the numbers of nodes and cells in a sidebar's tree and the actors
behind them, which are those of Firefox's own tree view. The names in the tree
and its title are checked."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_devtools
from harness import wait_for

PANES = 'Extensions.extensionServer.sidebarPanes()'
SIDEBAR = 'Elements.ElementsPanel.ElementsPanel.instance().sidebarPaneView'


class DevToolsPanelsElementsSidebarTest(FirefoxTest):
    hosts = ('mochi.test',)
    routes = head_devtools.ROUTES

    def select_sidebar(self, toolbox, extension, index, hidden=None):
        """testSidebarPanelSelect() for the add-on's sidebar at `index`."""
        toolbox.eval(f'{SIDEBAR}.showView({PANES}[{index}]).then(() => true)')
        self.is_(extension.await_message('devtools_sidebar_shown'), f'sidebar{index + 1}',
                 'Got the shown event on the extension sidebar')
        if hidden:
            self.is_(extension.await_message('devtools_sidebar_hidden'), hidden,
                     'Got the hidden event on the extension sidebar shown before')
        self.is_(toolbox.eval(f'{SIDEBAR}.tabbedPane().selectedTabId === {PANES}[{index}].viewId()'
                              f' && {PANES}[{index}].title()'),
                 f'Test Sidebar {index + 1}', 'Got the expected title on the active sidebar tab')

    def check_sidebar_text(self, toolbox, index, *texts):
        """Waits until the sidebar at `index` shows all of `texts`."""
        def text():
            return toolbox.eval(f'{PANES}[{index}].contentElement.deepTextContent()')
        wait_for(lambda: all(part in text() for part in texts),
                 what=f'{texts} in sidebar {index + 1}')

    def test_devtools_panels_elements_sidebar(self):
        tab = self.open_tab('http://mochi.test:8888/')

        extension = self.load_extension(
            manifest={'devtools_page': 'devtools_page.html'},
            files={
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_page.js': JS('''async function devtools_page() {
                  const sidebar1 =
                    await browser.devtools.panels.elements.createSidebarPane(
                      "Test Sidebar 1"
                    );
                  const sidebar2 =
                    await browser.devtools.panels.elements.createSidebarPane(
                      "Test Sidebar 2"
                    );
                  const sidebar3 =
                    await browser.devtools.panels.elements.createSidebarPane(
                      "Test Sidebar 3"
                    );
                  const sidebar4 =
                    await browser.devtools.panels.elements.createSidebarPane(
                      "Test Sidebar 4"
                    );

                  const onShownListener = (event, sidebarInstance) => {
                    browser.test.sendMessage(`devtools_sidebar_${event}`, sidebarInstance);
                  };

                  sidebar1.onShown.addListener(() => onShownListener("shown", "sidebar1"));
                  sidebar2.onShown.addListener(() => onShownListener("shown", "sidebar2"));
                  sidebar3.onShown.addListener(() => onShownListener("shown", "sidebar3"));
                  sidebar4.onShown.addListener(() => onShownListener("shown", "sidebar4"));

                  sidebar1.onHidden.addListener(() => onShownListener("hidden", "sidebar1"));
                  sidebar2.onHidden.addListener(() => onShownListener("hidden", "sidebar2"));
                  sidebar3.onHidden.addListener(() => onShownListener("hidden", "sidebar3"));
                  sidebar4.onHidden.addListener(() => onShownListener("hidden", "sidebar4"));

                  // Refresh the sidebar content on every inspector selection.
                  browser.devtools.panels.elements.onSelectionChanged.addListener(() => {
                    const expression = `
                      var obj = Object.create(null);
                      obj.prop1 = 123;
                      obj[Symbol('sym1')] = 456;
                      obj.cyclic = obj;
                      obj;
                    `;
                    sidebar1.setExpression(expression, "sidebar.setExpression rootTitle");
                  });

                  sidebar2.setObject({ anotherPropertyName: 123 });
                  sidebar3.setObject(
                    { propertyName: "propertyValue" },
                    "Optional Root Object Title"
                  );

                  browser.test.assertThrows(
                    () => sidebar4.setPage(browser.runtime.getURL("sidebar.html")),
                    /must be a relative URL/, "Sidebar pages take relative paths");
                  sidebar4.setPage("sidebar.html");

                  browser.test.sendMessage("devtools_page_loaded");
                }'''),
                'sidebar.html': head_devtools.create_page('sidebar.js', 'sidebar panel'),
                'sidebar.js': JS('''function sidebar() {
                  browser.test.sendMessage("sidebar-loaded");
                }'''),
            })
        extension.startup()

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools_page_loaded')
        toolbox.select('elements')
        wait_for(lambda: toolbox.selected_node() == 'BODY', what='the body to be selected')

        # Sidebar 1 (sidebar.setExpression).
        self.select_sidebar(toolbox, extension, 0)
        self.check_sidebar_text(toolbox, 0, 'cyclic', 'prop1', 'Symbol(sym1)',
                                'sidebar.setExpression rootTitle')

        # Sidebar 2 (sidebar.setObject without a root title).
        self.select_sidebar(toolbox, extension, 1, hidden='sidebar1')
        self.check_sidebar_text(toolbox, 1, 'anotherPropertyName', '123')

        # Sidebar 3 (sidebar.setObject with a root title).
        self.select_sidebar(toolbox, extension, 2, hidden='sidebar2')
        self.check_sidebar_text(toolbox, 2, 'propertyName', 'propertyValue',
                                'Optional Root Object Title')

        # Sidebar 4 (sidebar.setPage).
        self.select_sidebar(toolbox, extension, 3, hidden='sidebar3')
        extension.await_message('sidebar-loaded')

        # The sidebars go from the open toolbox with the add-on.
        extension.unload()
        wait_for(lambda: not toolbox.eval(f"{SIDEBAR}.tabbedPane().tabIds()"
                                          ".some(id => id.startsWith('extension-sidebar-'))"),
                 what='the sidebars to go')
        self.is_(toolbox.eval(f'{PANES}.length'), 0, 'No sidebar is left')
        self.assertTrue(toolbox.is_open())

        toolbox.close()
        self.browser.close_target(tab)
