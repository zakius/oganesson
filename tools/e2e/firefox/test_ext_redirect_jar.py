"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_redirect_jar.html.

The add-on's code is Firefox's, but for how it reads the frame's address: with
webNavigation.getAllFrames(), so it asks for that permission too. Firefox's test
reads it in the frame, which is of another origin, with SpecialPowers."""

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest


class RedirectJarTest(MochitestTest):

    def test_01_redirect_to_jar(self):
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {
                    'gecko': {
                        'id': 'redirect-to-jar@mochi.test',
                    },
                },
                'permissions': [
                    'webRequest',
                    'webRequestBlocking',
                    'webNavigation',
                    '<all_urls>',
                ],
                'web_accessible_resources': [
                    'finished.html',
                ],
            },
            use_addon_manager='temporary',
            files={
                'finished.html': """
        <!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
          </head>
          <body>
            <h1>redirected!</h1>
          </body>
        </html>
      """,
            },
            background=JS('''async () => {
      let redirectUrl = browser.runtime.getURL("finished.html");
      browser.webRequest.onBeforeRequest.addListener(() => {
        return {redirectUrl};
      }, {urls: ["*://*/intercept*"]}, ["blocking"]);

      let code = `new Promise(resolve => {
            var s = document.createElement('iframe');
            s.src = "/intercept?r=" + Math.random();
            s.onload = async () => {
              resolve(['loaded']);
            }
            s.onerror = () => resolve(['error']);
            document.documentElement.appendChild(s);
          });`;

      async function testSubFrameResource(tabId, code) {
        let [result] = await browser.tabs.executeScript(tabId, { code });
        // The new frame has the highest ID.
        let frames = await browser.webNavigation.getAllFrames({ tabId });
        frames.sort((a, b) => a.frameId - b.frameId);
        return [...result, frames.at(-1).url];
      }

      let tab = await browser.tabs.create({url: "http://mochi.test:8888/tests/toolkit/components/extensions/test/mochitest/file_sample.html"});
      let result = await testSubFrameResource(tab.id, code);
      browser.test.assertEq("loaded", result[0], "frame 1 loaded");
      browser.test.assertEq(redirectUrl, result[1], "frame 1 redirected");
      // If jar caching breaks redirects, this next test will fail (See Bug 1390346).
      result = await testSubFrameResource(tab.id, code);
      browser.test.assertEq("loaded", result[0], "frame 2 loaded");
      browser.test.assertEq(redirectUrl, result[1], "frame 2 redirected");
      await browser.tabs.remove(tab.id);
      browser.test.sendMessage("requestsCompleted");
    }'''))
        extension.startup()
        extension.await_message('requestsCompleted')
        extension.unload()
