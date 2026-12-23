"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_browserAction_popup_port.js.

The add-on's code is Firefox's, as it is. clickBrowserAction() is a real
click on the add-on's toolbar button.
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head


def script_page(url):
    return (f'<html><head><meta charset="utf-8"><script src="{url}"></script></head>'
            f'<body>{url}</body></html>')


class BrowserActionPopupPortTest(FirefoxTest):

    # Tests that message ports still function correctly after a browserAction popup
    # <browser> has been reparented.
    def test_01_browserActionPort(self):
        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_popup': 'popup.html',
                    'default_area': 'navbar',
                    'browser_style': True,
                },
            },
            background=JS('''function background() {
      new Promise(resolve => {
        browser.runtime.onConnect.addListener(port => {
          resolve(
            Promise.all([
              new Promise(r => port.onMessage.addListener(r)),
              new Promise(r => port.onDisconnect.addListener(r)),
            ])
          );
        });
      }).then(([msg]) => {
        browser.test.assertEq("Hallo.", msg, "Got expected message");
        browser.test.notifyPass("browserAction-popup-port");
      });
    }'''),
            files={
                'popup.html': script_page('popup.js'),
                'popup.js': JS('''function () {
        let port = browser.runtime.connect();
        window.onload = () => {
          setTimeout(() => {
            port.postMessage("Hallo.");
            window.close();
          }, 0);
        };
      }'''),
            })

        extension.startup()

        self.browser.click_view(head.action_button(self))

        extension.await_finish('browserAction-popup-port')
        extension.unload()
