"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_contentscript_incognito.html.

The add-on's code is Firefox's, as it is. Left out: the same again with
Firefox's pref network.cookie.cookieBehavior at 3."""

import json

from extension_test_utils import JS
from firefox.head_mochitest import DIR, MochitestTest


def return_headers(headers):
    """return_headers.sjs: the request's headers, with their names in lower case."""
    body = json.dumps({name.lower(): value for name, value in headers.items()})
    return 200, {'Content-Type': 'text/plain'}, body.encode()


class ContentScriptIncognitoTest(MochitestTest):
    routes = {f'{DIR}/return_headers.sjs': return_headers}

    def test_contentscript_incognito(self):
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={'content_scripts': [{
                'matches': ['http://mochi.test/*/file_sample.html'],
                'js': ['content_script.js'],
            }]},
            background=JS('''() => {
      let windowId;

      browser.test.onMessage.addListener(([msg, url]) => {
        if (msg === "open-window") {
          browser.windows.create({url, incognito: true}).then(window => {
            windowId = window.id;
          });
        } else if (msg === "close-window") {
          browser.windows.remove(windowId).then(() => {
            browser.test.sendMessage("done");
          });
        }
      });
    }'''),
            files={'content_script.js': JS('''async () => {
        const COOKIE = "foo=florgheralzps";
        document.cookie = COOKIE;

        let url = new URL("return_headers.sjs", location.href);

        let responses = [
          new Promise(resolve => {
            let xhr = new XMLHttpRequest();
            xhr.open("GET", url);
            xhr.onload = () => resolve(JSON.parse(xhr.responseText));
            xhr.send();
          }),

          fetch(url, {credentials: "include"}).then(body => body.json()),
        ];

        try {
          for (let response of await Promise.all(responses)) {
            browser.test.assertEq(COOKIE, response.cookie, "Got expected cookie header");
          }
          browser.test.notifyPass("cookies");
        } catch (e) {
          browser.test.fail(`Error: ${e}`);
          browser.test.notifyFail("cookies");
        }
      }''')})
        extension.startup()

        extension.send_message(['open-window', f'http://mochi.test:8888{DIR}/file_sample.html'])
        self.watch(self.browser.page('file_sample.html'))
        extension.await_finish('cookies')

        extension.send_message(['close-window'])
        extension.await_message('done')
        extension.unload()
