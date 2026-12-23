"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_browserAction_theme_icons.js.

Firefox reads the URL of the image that the button shows; this browser's
buttons have no URL, so each image file of the test is a PNG of a colour of
its own (IMAGES), and the port reads the colour on the screen, of the add-on's
toolbar button (head.action_button_state()), or for the "menupanel" area of
its row in the Extensions menu. Firefox's pref ui.systemUsesDarkTheme is the
browser's own light or dark mode (`prefs`).

This browser has no buttons in the tab strip, and a theme's popup colours
don't reach its menus, so these checks fail: the "tabstrip" area in
test_browseraction_theme_icons_different_toolbars, the "menupanel" one in
test_browseraction_theme_icons_overflow_panel, and
test_browseraction_theme_icons_menupanel_no_popup_colors.

Left out: the checks of Firefox's `lwt-popup` attribute, and
browseraction_theme_icons_vertical_tabs_titlebar, about Firefox's toolbar in
the title bar.
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head
from harness import wait_for
from test_importer import png

LIGHT_THEME_COLORS = {
    'frame': '#FFF',
    'tab_background_text': '#000',
}

DARK_THEME_COLORS = {
    'frame': '#000',
    'tab_background_text': '#FFF',
}

DEFAULT_ICON = 'default.png'
LIGHT_THEME_ICON = 'black.png'
DARK_THEME_ICON = 'white.png'

# None grey, which is how a disabled button shows.
IMAGES = {
    DEFAULT_ICON: (255, 128, 0),
    LIGHT_THEME_ICON: (0, 0, 192),
    DARK_THEME_ICON: (0, 192, 0),
}


def theme_icons(*sizes):
    return [{'dark': LIGHT_THEME_ICON, 'light': DARK_THEME_ICON, 'size': size} for size in sizes]


class ThemeIconsTest(FirefoxTest):
    prefs = {'browser': {'theme': {'color_scheme2': 1}}}  # Light.
    # The icon without a theme.
    default_theme_icon = LIGHT_THEME_ICON

    def shown_icon(self, area):
        """The name of the image that the add-on's button shows."""
        if area != 'menupanel':
            return head.action_button_state(self, IMAGES)['icon']
        self.browser.xdotool('mousemove', '650', '500')
        head.open_extensions_panel(self)
        try:
            row = self.browser.wait_view('ExtensionsMenuButton', Text='Generated extension')
            icon = head.check_image(self, row).center

            def shown():
                colour = self.browser.pixel(*icon)
                return next((name for name, rgb in IMAGES.items() if rgb == colour), None)
            # The panel fades in, and its icons with it.
            return wait_for(shown, timeout=3, what='the icon in the panel')
        finally:
            head.close_extensions_panel(self)

    def check_browser_action(self, expected_icon, area='navbar'):
        """testBrowserAction(). The theme takes a moment to show."""
        shown = []

        def matches():
            shown.append(self.shown_icon(area))
            return shown[-1] == expected_icon
        try:
            wait_for(matches, timeout=10, interval=0.5, what='the icon')
        except AssertionError:
            pass
        self.is_(shown[-1], expected_icon, f'Expected browser action icon to be {expected_icon}')

    def check_static_theme(self, theme_data, icons, expected_icon, with_default_icon=False,
                           default_area='navbar'):
        """testStaticTheme()."""
        browser_action = {'theme_icons': icons, 'default_area': default_area}
        if with_default_icon:
            browser_action['default_icon'] = DEFAULT_ICON
        extension = self.load_extension(
            manifest={'browser_action': browser_action},
            files={name: png(rgb) for name, rgb in IMAGES.items()})
        extension.startup()

        # Confirm that the browser action has the correct default icon before a theme is loaded.
        self.check_browser_action(LIGHT_THEME_ICON, default_area)

        theme = self.load_extension(manifest={'theme': {'colors': theme_data}})
        theme.startup()

        # Confirm that the correct icon is used when the theme is loaded.
        self.check_browser_action(expected_icon, default_area)

        theme.unload()

        # Confirm that the browser action has the correct default icon when the theme is unloaded.
        self.check_browser_action(LIGHT_THEME_ICON, default_area)

        extension.unload()

    def test_browseraction_theme_icons_light_theme(self):
        self.check_static_theme(LIGHT_THEME_COLORS, theme_icons(19), LIGHT_THEME_ICON,
                                with_default_icon=True)
        self.check_static_theme(LIGHT_THEME_COLORS, theme_icons(16, 32), LIGHT_THEME_ICON)

    def test_browseraction_theme_icons_dark_theme(self):
        self.check_static_theme(DARK_THEME_COLORS, theme_icons(19), DARK_THEME_ICON,
                                with_default_icon=True)
        self.check_static_theme(DARK_THEME_COLORS, theme_icons(16, 32), DARK_THEME_ICON)

    def test_browseraction_theme_icons_different_toolbars(self):
        theme_data = {
            'frame': '#000',
            'tab_background_text': '#fff',
            'toolbar': '#fff',
            'bookmark_text': '#000',
        }
        self.check_static_theme(theme_data, theme_icons(19), LIGHT_THEME_ICON,
                                with_default_icon=True)
        self.check_static_theme(theme_data, theme_icons(16, 32), LIGHT_THEME_ICON)
        self.check_static_theme(theme_data, theme_icons(19), DARK_THEME_ICON,
                                with_default_icon=True, default_area='tabstrip')
        self.check_static_theme(theme_data, theme_icons(16, 32), DARK_THEME_ICON,
                                default_area='tabstrip')

    def test_browseraction_theme_icons_overflow_panel(self):
        theme_data = {
            'popup': '#000',
            'popup_text': '#fff',
        }
        self.check_static_theme(theme_data, theme_icons(19), LIGHT_THEME_ICON,
                                with_default_icon=True)
        self.check_static_theme(theme_data, theme_icons(16, 32), LIGHT_THEME_ICON)

        self.check_static_theme(theme_data, theme_icons(19), DARK_THEME_ICON,
                                with_default_icon=True, default_area='menupanel')
        self.check_static_theme(theme_data, theme_icons(16, 32), DARK_THEME_ICON,
                                default_area='menupanel')

    def test_browseraction_theme_icons_menupanel_no_popup_colors(self):
        self.check_static_theme(DARK_THEME_COLORS, theme_icons(16, 32), DARK_THEME_ICON,
                                default_area='menupanel')

    # A light lwt-popup must win over the dark scheme of the rest of the theme.
    def test_browseraction_theme_icons_menupanel_light_popup(self):
        self.check_static_theme({**DARK_THEME_COLORS, 'popup': '#fff', 'popup_text': '#000'},
                                theme_icons(16, 32), LIGHT_THEME_ICON, default_area='menupanel')

    def check_dynamic_theme(self):
        """testDynamicTheme()."""
        theme_extension = self.load_extension(
            manifest={
                'permissions': ['theme'],
            },
            background=JS('''function() {
              browser.test.onMessage.addListener((msg, colors) => {
                if (msg === "update-theme") {
                  browser.theme.update({
                    colors: colors,
                  });
                  browser.test.sendMessage("theme-updated");
                }
              });
            }'''))

        theme_extension.startup()

        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_icon': DEFAULT_ICON,
                    'default_area': 'navbar',
                    'theme_icons': theme_icons(16, 32),
                },
            },
            files={name: png(rgb) for name, rgb in IMAGES.items()})

        extension.startup()

        # Confirm that the browser action has the default icon before a theme is set.
        self.check_browser_action(self.default_theme_icon)

        # Update the theme to a light theme.
        theme_extension.send_message('update-theme', LIGHT_THEME_COLORS)
        theme_extension.await_message('theme-updated')

        # Confirm that the dark icon is used for the light theme.
        self.check_browser_action(LIGHT_THEME_ICON)

        # Update the theme to a dark theme.
        theme_extension.send_message('update-theme', DARK_THEME_COLORS)
        theme_extension.await_message('theme-updated')

        # Confirm that the light icon is used for the dark theme.
        self.check_browser_action(DARK_THEME_ICON)

        # Unload the theme.
        theme_extension.unload()

        # Confirm that the icon matching the system color scheme is used when the
        # theme is unloaded.
        self.check_browser_action(self.default_theme_icon)

        extension.unload()

    def test_browseraction_theme_icons_dynamic_theme_light_system(self):
        self.check_dynamic_theme()


class ThemeIconsDarkSystemTest(FirefoxTest):
    prefs = {'browser': {'theme': {'color_scheme2': 2}}}  # Dark.
    default_theme_icon = DARK_THEME_ICON
    shown_icon = ThemeIconsTest.shown_icon
    check_browser_action = ThemeIconsTest.check_browser_action
    check_dynamic_theme = ThemeIconsTest.check_dynamic_theme

    def test_browseraction_theme_icons_dynamic_theme_dark_system(self):
        self.check_dynamic_theme()
