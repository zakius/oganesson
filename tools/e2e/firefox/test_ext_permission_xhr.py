"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_permission_xhr.js.

The requests' code is Firefox's, as it is. Left out:
- The content script's fetch and XMLHttpRequest in the page's hands, which
  Firefox's test gives it through wrappedJSObject (dubna#100).
- test_page_xhr, which reads the page's own fetch and XMLHttpRequest through
  `content` (dubna#100)."""

from extension_test_utils import FirefoxTest
from firefox.head_contentscript import DUMMY

RUN_TESTS = r'''  async function runTests(cx) {
    function xhr(XMLHttpRequest) {
      return url => {
        return new Promise((resolve, reject) => {
          let req = new XMLHttpRequest();
          req.open("GET", url);
          req.addEventListener("load", resolve);
          req.addEventListener("error", reject);
          req.send();
        });
      };
    }

    function run(shouldFail, fetch) {
      function passListener() {
        browser.test.succeed(`${cx}.${fetch.name} pass listener`);
      }

      function failListener() {
        browser.test.fail(`${cx}.${fetch.name} fail listener`);
      }

      /* eslint-disable no-else-return */
      if (shouldFail) {
        return fetch("http://example.org/example.txt").then(
          failListener,
          passListener
        );
      } else {
        return fetch("http://example.com/example.txt").then(
          passListener,
          failListener
        );
      }
      /* eslint-enable no-else-return */
    }

    try {
      await run(true, xhr(XMLHttpRequest));
      await run(false, xhr(XMLHttpRequest));
      await run(true, xhr(window.XMLHttpRequest));
      await run(false, xhr(window.XMLHttpRequest));
      await run(true, fetch);
      await run(false, fetch);
      await run(true, window.fetch);
      await run(false, window.fetch);
    } catch (err) {
      browser.test.fail(`Error: ${err} :: ${err.stack}`);
      browser.test.notifyFail("permission_xhr");
    }
  }'''

BACKGROUND = '''  async function background(runTestsFn) {
    await runTestsFn("bg");
    browser.test.notifyPass("permission_xhr");
  }'''


class PermissionXhrTest(FirefoxTest):
    hosts = ('xpcshell.test', 'example.com', 'example.org')
    routes = {'/example.txt': (200, {}, b'ok'), '/data/file_permission_xhr.html': DUMMY}

    def test_01_simple(self):
        extension = self.load_extension(
            background=f'({BACKGROUND})({RUN_TESTS})',
            manifest={
                'permissions': ['http://example.com/'],
                'content_scripts': [{
                    'matches': ['http://xpcshell.test/data/file_permission_xhr.html'],
                    'js': ['content.js'],
                }],
            },
            files={'content.js': f'''(async runTestsFn => {{
              await runTestsFn("content");
              browser.test.sendMessage("content-script-finished");
            }})({RUN_TESTS})'''})
        extension.startup()
        page = self.open_tab('http://xpcshell.test/data/file_permission_xhr.html')
        extension.await_message('content-script-finished')
        self.browser.close_target(page)
        extension.await_finish('permission_xhr')
        extension.unload()
