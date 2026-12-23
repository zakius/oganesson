"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_popup_requestPermission.js.

The add-on's code is Firefox's, as it is. clickBrowserAction() is a real
click on the add-on's toolbar button, and the user clicks Allow in the
prompt. Firefox's add-on names two icons that it doesn't have; here both are
there, each of one colour, so that the prompt shows which it takes. Left out:
the icon of the prompt for an add-on without icons, extensionGeneric.svg, a
file of Firefox's own.
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head
from test_importer import png

ICONS = {'icon-16.png': (255, 0, 0), 'icon-32.png': (0, 0, 255)}


class PopupRequestPermissionTest(FirefoxTest):

    def prompt_icons(self):
        """The icons of ICONS that the prompt with the Allow button shows."""
        allow = self.browser.wait_view('MdTextButton', Text='Allow')
        x, y = allow.center
        images = [view for view in self.browser.views('ImageView')
                  if view.visible and view.bounds['width'] >= 16
                  and abs(view.center[0] - x) < 600 and 0 < y - view.center[1] < 600]
        colours = [self.browser.pixel(*view.center) for view in images]
        return [name for name, colour in ICONS.items() if colour in colours]

    def verify_request_permission(self, manifest_props, files, expected_icon):
        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_popup': 'popup.html',
                },
                'optional_permissions': ['<all_urls>'],
                **manifest_props,
            },

            files={
                **files,
                'popup.html': '<meta charset="utf-8"><script src="popup.js"></script>',
                'popup.js': JS('''async () => {
        const success = await new Promise(resolve => {
          browser.test.withHandlingUserInput(() => {
            resolve(
              browser.permissions.request({
                origins: ["<all_urls>"],
              })
            );
          });
        });
        browser.test.assertTrue(
          success,
          "browser.permissions.request promise resolves"
        );
        browser.test.sendMessage("done");
      }'''),
            })

        extension.startup()
        self.browser.click_view(head.action_button(self))
        # The popup asks as it loads.
        self.wait_reports(lambda: any(view.visible for view in
                                      self.browser.views('MdTextButton', Text='Allow')),
                          'the permission prompt')
        if expected_icon:
            self.is_(self.prompt_icons(), [expected_icon],
                     'expected the correct icon on the notification')

        # The prompt ignores clicks for a moment after it shows, so Allow is
        # clicked until the request settles.
        def allowed():
            for button in self.browser.views('MdTextButton', Text='Allow'):
                if button.visible:
                    self.browser.click_view(button)
            return any(message[0] == 'done' for message in extension.messages)
        self.wait_reports(allowed, 'the permission')
        extension.await_message('done')
        extension.unload()

    def test_01_popup_requestPermission_resolve(self):
        self.verify_request_permission({}, {}, None)

    def test_02_popup_requestPermission_resolve_custom_icon(self):
        self.verify_request_permission(
            {
                'icons': {
                    '16': 'icon-16.png',
                    '32': 'icon-32.png',
                },
            },
            {name: png(colour) for name, colour in ICONS.items()},
            'icon-32.png')
