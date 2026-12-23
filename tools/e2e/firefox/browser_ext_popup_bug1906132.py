"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_popup_bug1906132.js.

The add-on's code is Firefox's, as it is. clickBrowserAction() is a real
click on the add-on's toolbar button. Firefox's popup browser is the popup's
web view (head_pageAction.popup_web_view()).
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head_browserAction, head_pageAction


class PopupBug1906132Test(FirefoxTest):

    def test_01_bug_1906132(self):
        extension = self.load_extension(
            background=JS('function background() {}'),

            manifest={
                'browser_action': {
                    'default_popup': 'popup.html',
                    'default_area': 'navbar',
                    'browser_style': False,
                },
            },

            files={
                'popup.html': '''
<!doctype html>
<style>
:root, body, #root {
  margin: 0;
  height: 100%;
  min-height: 100%;
  width: auto;
  min-width: 320px;
}
:root {
  background: red;
}
body {
  background: green;
}
#content {
  height: 200px;
}
</style>
<div id="root">
  <div id="content">
    some content
  </div>
</div>
''',
            })

        extension.startup()

        head_browserAction.open_browser_action_panel(self, extension, pinned=True)

        self.is_(head_pageAction.popup_web_view(self).bounds['height'], 200,
                 'Should be the right height')

        head_browserAction.close_browser_action(self, extension)
        extension.unload()
