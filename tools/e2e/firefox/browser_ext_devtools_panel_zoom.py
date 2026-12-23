"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_devtools_panel_zoom.js.

Firefox adds the devtools page of an add-on that starts while a toolbox is open
to that toolbox. Chromium loads devtools pages only when DevTools opens, so the
first task fails. The second one is of the panel's zoom alone, and starts the
add-on before it opens the toolbox, so that it can check it.

A frame's zoom is its devicePixelRatio over that of the tab, which isn't
zoomed. https://example.com is plain HTTP here."""

import operator

from extension_test_utils import JS, FirefoxTest
from firefox import head_devtools
from harness import wait_for

KEYS = {'+': ('Equal', 187), '-': ('Minus', 189), '0': ('Digit0', 48)}


class DevToolsPanelZoomTest(FirefoxTest):
    hosts = ('mochi.test', 'example.com')
    routes = head_devtools.ROUTES

    def load_panel_extension(self):
        extension = self.load_extension(
            manifest={'devtools_page': 'devtools_page.html'},
            files={
                'devtools_page.js': JS('''async function() {
                  await browser.devtools.panels.create(
                    "Test Panel",
                    "fake-icon.png",
                    "devtools_panel.html"
                  );
                  browser.test.sendMessage("devtools_panel_created");
                }'''),
                'devtools_panel.js': JS('''function() {
                  browser.test.sendMessage("devtools_panel_loaded");
                }'''),
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_panel.html': head_devtools.create_page('devtools_panel.js'),
            })
        extension.startup()
        return extension

    def open_panel(self, toolbox, extension):
        """The rest of loadExtensionAndPanel(): the panel's page."""
        extension.await_message('devtools_panel_created')
        toolbox.select(toolbox.extension_panels(extension)[0])
        extension.await_message('devtools_panel_loaded')
        return self.browser.page(f'{extension.id}/devtools_panel.html')

    def synthesize_zoom_shortcut(self, toolbox, key):
        """synthesizeZoomShortcut(): waits until the toolbox has zoomed."""
        old_zoom = toolbox.page.eval('devicePixelRatio')
        code, key_code = KEYS[key]
        for event in ('rawKeyDown', 'keyUp'):
            toolbox.page.call('Input.dispatchKeyEvent', type=event, modifiers=2, key=key,
                              code=code, windowsVirtualKeyCode=key_code)
        wait_for(lambda: toolbox.page.eval('devicePixelRatio') != old_zoom,
                 what=f'the toolbox to zoom after Ctrl+{key}')

    def test_01_devtools_panel_zoom_initial(self):
        tab = self.open_tab('http://example.com/')
        toolbox = head_devtools.open_toolbox_for_tab(self, tab)

        # Zoom the toolbox before we load the extension and panel.
        self.synthesize_zoom_shortcut(toolbox, '+')

        extension = self.load_panel_extension()
        panel = self.open_panel(toolbox, extension)
        self.is_(panel.eval('devicePixelRatio'), toolbox.page.eval('devicePixelRatio'),
                 'Panel should initially be zoomed when toolbox was already zoomed')

        panel.close()
        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)

    def test_02_devtools_panel_zoom_dynamic(self):
        tab = self.open_tab('http://example.com/')
        extension = self.load_panel_extension()
        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        panel = self.open_panel(toolbox, extension)

        def zoom():
            return panel.eval('devicePixelRatio')

        for key, changed, message in (
                ('+', operator.gt, 'Panel zoom should increase after Ctrl++'),
                ('+', operator.gt, 'Panel zoom should increase after another Ctrl++'),
                ('-', operator.lt, 'Panel zoom should decrease after Ctrl+-')):
            old_zoom = zoom()
            self.synthesize_zoom_shortcut(toolbox, key)
            wait_for(lambda: zoom() != old_zoom, what='the panel to zoom')
            self.check(changed(zoom(), old_zoom), message)

        self.synthesize_zoom_shortcut(toolbox, '0')
        wait_for(lambda: zoom() == tab.eval('devicePixelRatio'),
                 what='the panel zoom to be reset to 1.0 after Ctrl+0')

        panel.close()
        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)
