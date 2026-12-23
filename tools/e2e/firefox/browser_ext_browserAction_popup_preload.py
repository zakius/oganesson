"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_browserAction_popup_preload.js.

Firefox loads a popup when the mouse button goes down on the add-on's button,
and throws it away when the click doesn't end there. This browser loads it
when the click ends. The port checks what the add-on and the user see of each
click, with real mouse events: a click that ends elsewhere opens no popup and
leaves no activeTab permission, one that ends on the button opens the popup, a
disabled button opens none, the popup of a first click sees the tab's title,
and a popup that closes itself as it loads doesn't show.

The add-ons' code is Firefox's, as it is, but for the first one, which gets an
empty background, where the port reads whether activeTab is granted
(browser_ext_pageAction_activeTab.has_active_tab_permission()).

Left out: `pendingPopup`, `pendingPopupTimeout` and `activeTabForPreload`,
Gecko internals; that activeTab is granted while the button is still down,
which only Firefox's early load needs; and the disabled button's `disabled`
attribute.
"""

import time

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_browserAction, head_pageAction
from firefox.browser_ext_pageAction_activeTab import has_active_tab_permission
from harness import Page


def script_page(url):
    return (f'<html><head><meta charset="utf-8"><script src="{url}"></script></head>'
            f'<body>{url}</body></html>')


class BrowserActionPopupPreloadTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'},
                    b'<!DOCTYPE html><title>mochitest index /</title>')}

    def mouse_down(self):
        """The left mouse button goes down on the add-on's button."""
        x, y = head.action_button(self).center
        self.browser.xdotool('mousemove', str(x), str(y))
        self.browser.xdotool('mousedown', '1')

    def mouse_up(self):
        self.browser.xdotool('mouseup', '1')

    def cancel_click(self):
        """The mouse button goes up over the page."""
        x, y = head.window_view(self, 'ContentsWebView').center
        self.browser.xdotool('mousemove', str(x), str(y))
        self.mouse_up()
        time.sleep(0.5)

    def assert_no_popup(self, extension):
        self.is_(head_pageAction.popup_targets(self, extension), [], 'Have no popup page')
        self.is_(head_pageAction.popup_view(self), None, 'Popup panel should not show')

    def test_01_browser_action_click_canceled(self):
        tab = self.open_tab('http://example.com/')
        self.addCleanup(self.browser.close_target, tab)

        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_popup': 'popup.html',
                    'default_area': 'navbar',
                    'browser_style': True,
                },
                'permissions': ['activeTab'],
            },

            background='',

            files={
                'popup.html': '<!DOCTYPE html><html><head><meta charset="utf-8"></head></html>',
            })

        extension.startup()

        # Test canceled click.
        self.mouse_down()
        self.cancel_click()

        self.assert_no_popup(extension)
        self.is_(has_active_tab_permission(self, extension), False,
                 'Permission was revoked from tab')

        # Test completed click.
        self.mouse_down()
        self.mouse_up()

        head_pageAction.await_extension_panel(self, extension)
        head_browserAction.close_browser_action(self, extension)

        extension.unload()

    def test_02_browser_action_disabled(self):
        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_popup': 'popup.html',
                    'default_area': 'navbar',
                    'browser_style': True,
                },
            },

            background=JS('''async function () {
      await browser.browserAction.disable();
      browser.test.sendMessage("browserAction-disabled");
    }'''),

            files={
                'popup.html': '<!DOCTYPE html><html><head><meta charset="utf-8">'
                              '<script src="popup.js"></script></head></html>',
                'popup.js': JS('''function () {
        browser.test.fail("Should not get here");
      }'''),
            })

        extension.startup()

        extension.await_message('browserAction-disabled')

        # Test canceled click.
        self.mouse_down()
        self.cancel_click()

        self.assert_no_popup(extension)

        # Test completed click.
        self.mouse_down()
        self.mouse_up()

        # Give the popup a chance to load and trigger a failure, if it was
        # erroneously opened.
        time.sleep(0.5)
        self.assert_no_popup(extension)
        # The click opens the add-on's context menu, as in Chromium.
        head.close_context_menu(self)

        extension.unload()

    def test_03_browser_action_tab_population(self):
        # Note: This test relates to https://bugzilla.mozilla.org/show_bug.cgi?id=1310019
        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_popup': 'popup.html',
                    'default_area': 'navbar',
                    'browser_style': True,
                },
                'permissions': ['activeTab'],
            },

            files={
                'popup.html': script_page('popup.js'),
                'popup.js': JS('''function () {
        browser.tabs.query({ active: true, currentWindow: true }).then(tabs => {
          browser.test.assertEq(
            "mochitest index /",
            tabs[0].title,
            "Tab has the expected title on first click"
          );
          browser.test.sendMessage("tabTitle");
        });
      }'''),
            })

        before = {target['id'] for target in self.browser.targets()}
        window = head.open_new_browser_window(self)
        page = Page(next(target for target in self.browser.targets()
                         if target['id'] not in before and target['type'] == 'page'))
        self.load_url(page, 'http://example.com/')
        page.close()

        extension.startup()

        self.mouse_down()

        time.sleep(0.1)

        self.mouse_up()

        extension.await_message('tabTitle')

        extension.unload()
        head.close_window(self, window)

    def test_04_close_popup_during_preload(self):
        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_popup': 'popup.html',
                    'default_area': 'navbar',
                    'browser_style': True,
                },
            },

            files={
                'popup.html': script_page('popup.js'),
                'popup.js': JS('''function () {
        browser.test.sendMessage("popup_loaded");
        window.close();
      }'''),
            })

        extension.startup()

        self.mouse_down()
        self.mouse_up()

        extension.await_message('popup_loaded')

        # The popup panel may become visible after the ViewShowing event. Wait a bit
        # to ensure that the popup is not shown when window.close() was used.
        time.sleep(0.5)
        self.assert_no_popup(extension)

        extension.unload()
