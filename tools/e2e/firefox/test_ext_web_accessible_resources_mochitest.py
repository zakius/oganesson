"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_web_accessible_resources.html.

The page loads the frames, the image and the script itself
(head_webAccessible.py), and a frame counts as loaded when the add-on's page in
it runs. frame.js, which says so, is accessible too, since a sandboxed frame has
another origin than the add-on.

Left out:

- The same loads from a content script: they are the page's own here too.
- An add-on that opens a page of another add-on which isn't in its
  web_accessible_resources. Firefox lets a Manifest V2 add-on do that, and
  Chromium's check stays.
- Firefox's errors in the console for a refused load.
"""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import HTML
from firefox.head_mochitest import MochitestTest
from firefox.head_webAccessible import (FRAME_FILES, FRAME_PAGE, IMAGE, PAGE, load_element,
                                        load_frame)


class WebAccessibleResourcesFramesTest(MochitestTest):
    routes = {
        '/page.html': PAGE,
        # file_mixed.html, whose image the page adds.
        '/file_mixed.html': PAGE,
        # What a frame with srcdoc has in it.
        '/image_bad.png': (404, HTML, b''),
    }

    def check_web_accessible_resources(self, manifest, should_load=True):
        extension = self.load_extension(
            manifest=manifest,
            files={
                'accessible.html': FRAME_PAGE,
                'inaccessible.html': FRAME_PAGE,
                'wild1.html': FRAME_PAGE,
                'wild2.htm': FRAME_PAGE,
                **FRAME_FILES,
            })
        extension.startup()

        page = self.open_tab('https://example.com/page.html')
        for path, loads, sandbox in [
            ('accessible.html', should_load, None),
            ('accessible.html?foo=bar', should_load, None),
            ('accessible.html#!foo=bar', should_load, None),
            ('accessible.html', should_load, 'allow-scripts'),
            ('accessible.html', should_load, 'allow-same-origin allow-scripts'),
            ('inaccessible.html', False, None),
            ('inaccessible.html', False, 'allow-same-origin allow-scripts'),
            ('wild1.html', should_load, None),
            ('wild2.htm', False, None),
        ]:
            url = f'chrome-extension://{extension.id}/{path}'
            # Sandboxed pages with an opaque origin do not get browser api.
            api = not sandbox or 'allow-same-origin' in sandbox
            reported = f'moz-extension://{extension.id}/{path}'
            self.is_(load_frame(page, url, sandbox), {'url': reported, 'api': api} if loads else None,
                     f'{path} with the sandbox {sandbox!r}')

        # The same from a frame with srcdoc, whose origin is the page's.
        for path, loads, sandbox in [
            ('accessible.html', should_load, 'allow-scripts'),
            ('inaccessible.html', False, 'allow-same-origin allow-scripts'),
        ]:
            url = f'chrome-extension://{extension.id}/{path}'
            message = page.eval('''(async (url, sandbox) => {
              const frame = document.createElement("iframe");
              frame.srcdoc = "<body></body>";
              const loaded = new Promise(resolve => { frame.onload = resolve; });
              document.body.append(frame);
              await loaded;
              const inner = frame.contentDocument.createElement("iframe");
              inner.setAttribute("sandbox", sandbox);
              inner.src = url;
              let message = null;
              frame.contentWindow.addEventListener("message", event => {
                message = event.data;
              });
              const innerLoaded = new Promise(resolve => { inner.onload = resolve; });
              frame.contentDocument.body.append(inner);
              await innerLoaded;
              await new Promise(resolve => setTimeout(resolve, 300));
              frame.remove();
              return message?.url ?? null;
            })''' + f'({url!r}, {sandbox!r})')
            self.is_(message, f'moz-extension://{extension.id}/{path}' if loads else None, f'{path} in a frame with srcdoc')

        self.browser.close_target(page)
        extension.unload()

    def test_01_web_accessible_resources_v2(self):
        self.check_web_accessible_resources({
            'manifest_version': 2,
            'web_accessible_resources': ['/accessible.html', 'wild*.html', 'frame.js'],
        })

    def test_02_web_accessible_resources_v3(self):
        self.check_web_accessible_resources({
            'manifest_version': 3,
            'web_accessible_resources': [{
                'resources': ['/accessible.html', 'wild*.html', 'frame.js'],
                'matches': ['*://example.com/*'],
            }],
            'host_permissions': ['*://example.com/*'],
            'granted_host_permissions': True,
        })

    def test_03_web_accessible_resources_v3_by_id(self):
        self.check_web_accessible_resources({
            'manifest_version': 3,
            'browser_specific_settings': {'gecko': {'id': 'extension_wac@mochitest'}},
            'web_accessible_resources': [{
                'resources': ['/accessible.html', 'wild*.html', 'frame.js'],
                'extension_ids': ['extension_wac@mochitest'],
            }],
            'host_permissions': ['*://example.com/*'],
            'granted_host_permissions': True,
        }, should_load=False)

    def test_04_web_accessible_resources_mixed_content(self):
        extension = self.load_extension(
            manifest={'web_accessible_resources': ['image.png', 'test_script.js']},
            files={
                'test_script.js': 'globalThis.scriptRan = true;',
                'image.png': IMAGE,
            })
        extension.startup()
        base = f'chrome-extension://{extension.id}'

        page = self.open_tab('https://example.com/file_mixed.html')
        self.is_(load_element(page, 'img', 'http://example.com/image_bad.png'), False,
                 'Image was blocked')
        self.is_(load_element(page, 'img', f'{base}/image.png'), True, 'Image was loaded')
        self.is_(load_element(page, 'script', f'{base}/test_script.js'), True, 'Script was loaded')
        self.is_(page.eval('scriptRan'), True, 'The script ran')

        self.browser.close_target(page)
        extension.unload()


class WebAccessibleResourcesTabsTest(FirefoxTest):

    # MV2 extensions open their own pages when they are not listed in
    # web_accessible_resources.
    def test_01_web_accessible_resources_extensions_MV2(self):
        extension = self.load_extension(
            manifest={'browser_specific_settings': {'gecko': {'id': 'this-mv2@mochitest'}}},
            background=JS(r'''  function background() {
    let newtab;
    let win;
    let expectUrl;
    browser.tabs.onUpdated.addListener(async (tabId, changeInfo, tab) => {
      if (!expectUrl || tab.url != expectUrl || changeInfo.status !== "complete") {
        return;
      }
      expectUrl = undefined;
      browser.test.log(`onUpdated ${JSON.stringify(changeInfo)} ${tab.url}`);
      browser.test.sendMessage("onUpdated", tab.url);
    });
    browser.test.onMessage.addListener(async (msg, url) => {
      browser.test.log(`onMessage ${msg} ${url}`);
      expectUrl = url;
      if (msg == "create") {
        newtab = await browser.tabs.create({ url });
        browser.test.assertTrue(
          newtab.id !== browser.tabs.TAB_ID_NONE,
          "New tab was created."
        );
      } else if (msg == "update") {
        await browser.tabs.update(newtab.id, { url });
      } else if (msg == "remove") {
        await browser.tabs.remove(newtab.id);
        newtab = null;
        browser.test.sendMessage("completed");
      } else if (msg == "open-window") {
        win = await browser.windows.create({ url });
      } else if (msg == "close-window") {
        await browser.windows.remove(win.id);
        browser.test.sendMessage("completed");
        win = null;
      }
    });
  }'''),
            files={
                'page.html': '<!DOCTYPE html><html><head><meta charset="utf-8"></head></html>',
            })
        extension.startup()
        url = f'moz-extension://{extension.id}/page.html'

        def check_tabs_action(action, target):
            extension.send_message(action, target)
            self.is_(extension.await_message('onUpdated'), target, 'extension url was loaded')

        check_tabs_action('create', f'{url}?q=1')
        check_tabs_action('update', f'{url}?q=2')
        extension.send_message('remove')
        extension.await_message('completed')
        check_tabs_action('open-window', f'{url}?q=3')
        extension.send_message('close-window')
        extension.await_message('completed')

        extension.unload()
