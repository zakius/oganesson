"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_browserAction_area.js.

The add-ons are Firefox's. An add-on's button is in the toolbar when it is
pinned there, and in the Extensions menu (Firefox's add-ons panel) when it
isn't. This browser has one place for a pinned button: `default_area` navbar,
tabstrip and personaltoolbar all pin it to the toolbar. Firefox puts the button
in the add-ons panel without a `default_area`: the port turns off this
browser's setting that pins new extensions (head.NOT_PINNED_BY_DEFAULT).

Left out: the tasks with Firefox's enterprise policies
(ExtensionSettings.default_area), with its vertical tabs and with its
bookmarks toolbar never shown, which move the button from a tab strip or
bookmarks toolbar that can't show it: the button is in neither here.
"""

import time

from extension_test_utils import FirefoxTest
from firefox import head
from harness import wait_for

TOOLBAR = 'toolbar'
EXTENSIONS_MENU = 'Extensions menu'


class BrowserActionAreaTest(FirefoxTest):
    prefs = head.NOT_PINNED_BY_DEFAULT

    def in_toolbar(self):
        return any(view.visible for view in
                   self.browser.views('ToolbarActionView', TooltipText='Generated extension'))

    def in_area(self, area, expected_area):
        """testInArea()"""
        manifest = {
            'browser_action': {
                'browser_style': True,
            },
        }
        if area:
            manifest['browser_action']['default_area'] = area
        extension = self.load_extension(manifest=manifest)
        extension.startup()
        if expected_area == TOOLBAR:
            wait_for(self.in_toolbar, what="the add-on's button in the toolbar")
        else:
            # The menu has a row for the add-on.
            head.open_extensions_panel(self)
            self.browser.wait_view('ExtensionsMenuButton', Text='Generated extension')
            head.close_extensions_panel(self)
            time.sleep(0.5)
            self.is_(self.in_toolbar(), False, 'widget located in correct area')
        extension.unload()

    def test_01_browser_action_default_area(self):
        self.in_area(None, EXTENSIONS_MENU)

    def test_02_browser_action_in_toolbar(self):
        self.in_area('navbar', TOOLBAR)

    def test_03_browser_action_in_menu_panel(self):
        self.in_area('menupanel', EXTENSIONS_MENU)

    def test_04_browser_action_in_tab_strip(self):
        self.in_area('tabstrip', TOOLBAR)

    def test_05_browser_action_in_personal_toolbar(self):
        self.in_area('personaltoolbar', TOOLBAR)
