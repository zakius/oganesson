"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_contentscript_getFrameId.html.

The pages are Firefox's, over http: from the test's server. The task's last
part isn't here: it waits until a closed popup's window is one of Gecko's dead
objects, which Chromium doesn't have. The host permission is in `permissions`,
where Manifest V2 has it; Firefox's test has it in `host_permissions`."""

from extension_test_utils import JS, FirefoxTest

HTML = {'Content-Type': 'text/html; charset=utf-8'}
BASE = '/tests/toolkit/components/extensions/test/mochitest'
PAGES = {
    'file_contains_iframe.html':
        f'<iframe src="//example.org{BASE}/file_contains_img.html"></iframe>',
    'file_contains_img.html': '<title>file contains img</title>',
    'file_WebNavigation_page1.html':
        '<iframe src="file_WebNavigation_page2.html" width="200" height="200"></iframe>',
    'file_WebNavigation_page2.html': '',
    'file_with_xorigin_frame.html':
        f'<iframe src="http://example.net{BASE}/file_sample.html"></iframe>',
    'file_sample.html': '<div id="test">Sample text</div>',
    'file_with_subframes_and_embed.html': """
<iframe src="file_contains_iframe.html"></iframe>
<iframe src="file_WebNavigation_page1.html"></iframe>
<iframe src="file_with_xorigin_frame.html"></iframe>
<embed type="text/html" src="file_sample.html"></embed>
<object type="text/html" data="file_contains_img.html"></object>""",
}


class ContentscriptGetFrameIdTest(FirefoxTest):
    hosts = ('example.org', 'example.net')
    routes = {f'{BASE}/{name}': (200, HTML, f'<!DOCTYPE HTML>{body}'.encode())
              for name, body in PAGES.items()}

    def test_01_runtime_getFrameId_invalid(self):
        extension = self.load_extension(background=JS(r'''async function background() {
      let proxy = new Proxy(window, {});
      let proto = Object.create(window);

      class FakeFrame extends HTMLIFrameElement {
        constructor() {
          super();
          console.log("FakeFrame ctor");  // eslint-disable-line
        }
      }
      customElements.define('fake-frame', FakeFrame, { extends: 'iframe' });
      let custom = document.createElement("fake-frame");

      let invalid = [null, 13, "blah", document.body, proxy, proto, custom];

      for (let value of invalid) {
        browser.test.assertThrows(
          () => browser.runtime.getFrameId(value),
          "Invalid argument: target is not a valid window or frame element.",
          "Correct exception thrown."
        );
      }

      let detached = document.createElement("iframe");
      let id = browser.runtime.getFrameId(detached);
      browser.test.assertEq(id, -1, "Detached iframe has no frameId.");

      browser.test.sendMessage("done");
    }'''))
        extension.startup()
        extension.await_message('done')
        extension.unload()

    def test_02_contentscript_runtime_getFrameId(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['webNavigation', 'tabs', 'http://example.org/'],
            },
            files={
                'cs.js': JS(r'''function() {
        browser.test.log(`Content script loaded on: ${location.href}`);
        let parents = {};

        // Recursivelly walk descendant frames and get parent frameIds.
        function visit(win) {
          let frameId = browser.runtime.getFrameId(win);
          let parentId = browser.runtime.getFrameId(win.parent);
          parents[frameId] = (win.parent != win) ? parentId : -1;

          try {
            let frameEl = browser.runtime.getFrameId(win.frameElement);
            browser.test.assertEq(frameId, frameEl, "frameElement id correct");
          } catch (e) {
            // Can't access a cross-origin .frameElement.
          }

          for (let i = 0; i < win.frames.length; i++) {
            visit(win.frames[i]);
          }
        }
        visit(window);

        // Add the <embed> frame if it exists.
        let embed = document.querySelector("embed");
        if (embed) {
          let id = browser.runtime.getFrameId(embed);
          parents[id] = 0;
        }

        // Add the <object> frame if it exists.
        let object = document.querySelector("object");
        if (object) {
          let id = browser.runtime.getFrameId(object);
          parents[id] = 0;
        }

        browser.test.log(`Parents tree: ${JSON.stringify(parents)}`);
        return parents;
      }'''),
            },
            background=JS(r'''async function background() {
      let base = "http://example.org/tests/toolkit/components/extensions/test/mochitest";
      let files = {
        "file_contains_iframe.html": 2,
        "file_WebNavigation_page1.html": 2,
        "file_with_xorigin_frame.html": 2,
        // Contains all of the above.
        "file_with_subframes_and_embed.html": 9,
      };

      for (let [file, count] of Object.entries(files)) {
        let tab;
        let completed = new Promise(resolve => {
          browser.webNavigation.onCompleted.addListener(function cb(details) {
            browser.test.log(`onCompleted: ${JSON.stringify(details)}`);

            if (details.tabId === tab?.id && details.frameId === 0) {
              browser.webNavigation.onCompleted.removeListener(cb);
              resolve();
            }
          });
        });

        browser.test.log(`Load a test page: ${file}`);
        tab = await browser.tabs.create({ url: `${base}/${file}` });
        await completed;

        let [parents] = await browser.tabs.executeScript(tab.id, {
          file: "cs.js"
        });

        let all = await browser.webNavigation.getAllFrames({ tabId: tab.id });
        browser.test.log(`getAllFrames: ${JSON.stringify(all)}`);

        browser.test.assertEq(all.length, count, "All frames accounted for.");

        browser.test.assertEq(
          Object.keys(parents).length,
          count,
          "All frames accounted for from content script."
        );

        for (let frame of all) {
          browser.test.assertEq(
            frame.parentFrameId,
            parents[frame.frameId],
            "Correct frame ancestor info."
          );
        }

        await browser.tabs.remove(tab.id);
      }

      browser.test.sendMessage("done");
    }'''))
        extension.startup()
        extension.await_message('done')
        extension.unload()
