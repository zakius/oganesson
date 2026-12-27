"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_mousewheel_zoom.js.

The add-ons' code is Firefox's, but that they read devicePixelRatio, the page's
zoom here, for SpecialPowers.getFullZoom(). Ctrl and the wheel are real input over
the view. The user opens the sidebar, which Firefox opens as it installs the
add-on."""

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_browserAction, head_pageAction
from harness import wait_for

PANEL_HTML = '''
        <!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
            <script src="panel.js"></script>
          </head>
          <body>
            <h1>Please Zoom Me</h1>
          </body>
        </html>
      '''
CONTENT_SCRIPT = '''function contentScript() {
    // eslint-disable-next-line mozilla/balanced-listeners
    document.addEventListener("mousedown", () => {
      // Send the zoom level back as a "zoom" message.
      const zoom = devicePixelRatio.toFixed(2);
      browser.test.sendMessage("zoom", zoom);
    });
  }'''
SIDEBAR_CONTENT_SCRIPT = '''function sidebarContentScript() {
    // eslint-disable-next-line mozilla/balanced-listeners
    document.addEventListener("mousedown", () => {
      // Send the zoom level back as a "zoom" message.
      const zoom = devicePixelRatio.toFixed(2);
      browser.test.sendMessage("zoom", zoom);
    });
    browser.test.sendMessage("content-loaded");
  }'''
PAGE_ACTION_BACKGROUND_SCRIPT = '''function pageActionBackgroundScript() {
    browser.tabs.query({ active: true, currentWindow: true }, tabs => {
      const tabId = tabs[0].id;

      browser.pageAction.show(tabId).then(() => {
        browser.test.sendMessage("content-loaded");
      });
    });
  }'''
WHEEL_UP, WHEEL_DOWN = '4', '5'


class MousewheelZoomTest(FirefoxTest):

    def load_panel(self, manifest, script=CONTENT_SCRIPT, background=None):
        extension = self.load_extension(
            manifest=manifest,
            use_addon_manager='temporary',
            files={
                'panel.html': PANEL_HTML,
                'panel.js': JS(script),
            },
            background=background)
        extension.startup()
        return extension

    def check_zoom(self, extension, page, view):
        """The rest of test_mousewheel_zoom(): `page` shows in the browser's
        view of the class `view`."""
        def zoom():
            """promiseBrowserZoom()."""
            page.click('html')
            return extension.await_message('zoom')

        def ctrl_wheel(button):
            """Turns the wheel, and waits until the page has another zoom."""
            before = page.eval('devicePixelRatio')
            x, y = self.browser.wait_view(view).center
            self.browser.xdotool('mousemove', str(x), str(y), 'keydown', 'ctrl', 'click', button,
                                 'keyup', 'ctrl')
            wait_for(lambda: page.eval('devicePixelRatio') != before, what='another zoom')

        initial_zoom = zoom()
        ctrl_wheel(WHEEL_UP)
        self.assertGreater(float(zoom()), float(initial_zoom), 'zoom was changed as expected')
        ctrl_wheel(WHEEL_DOWN)
        self.assertEqual(zoom(), initial_zoom, 'zoom was restored as expected')
        extension.unload()

    def test_01_sidebar(self):
        extension = self.load_panel({'sidebar_action': {'default_panel': 'panel.html'}},
                                    SIDEBAR_CONTENT_SCRIPT)
        head.show_sidebar(self, extension)
        extension.await_message('content-loaded')
        page = self.browser.page(f'{extension.id}/panel.html')
        # A side panel gives its page a size once the page has loaded.
        wait_for(lambda: page.eval('innerWidth > 0', gesture=False), what='the side panel to show')
        self.check_zoom(extension, page, 'SidePanel')

    def test_02_browser_action(self):
        extension = self.load_panel({'browser_action': {'default_popup': 'panel.html',
                                                        'default_area': 'navbar'}})
        page = head_browserAction.open_browser_action_panel(self, extension, pinned=True)
        self.check_zoom(extension, page, 'ExtensionViewViews')

    def test_03_page_action(self):
        extension = self.load_panel({'page_action': {'default_popup': 'panel.html'}},
                                    background=JS(PAGE_ACTION_BACKGROUND_SCRIPT))
        extension.await_message('content-loaded')
        head.click_page_action(self, extension)
        page = head_pageAction.await_extension_panel(self, extension)
        self.check_zoom(extension, page, 'ExtensionViewViews')
