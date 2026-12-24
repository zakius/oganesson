"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_web_accessible_incognito.html.

An add-on opens a private window, whose page tries to load the resources of
another add-on that may not run there (head_webAccessible.py). Firefox's test
looks for the refused script and frame in the browser's console: here the page
tells that neither ran.
"""

from extension_test_utils import JS, FirefoxTest
from firefox.head_webAccessible import (FRAME_FILES, FRAME_PAGE, IMAGE, PAGE, load_element,
                                        load_frame)
from harness import Page, wait_for

URL = 'http://example.com/file_sample.html'


class WebAccessibleIncognitoTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/file_sample.html': PAGE}

    def test_01_web_accessible_resources_incognito(self):
        # This extension will not have access to private browsing so its
        # accessible resources should not be able to load in them.
        extension = self.load_extension(
            manifest={
                'web_accessible_resources': [
                    'image.png', 'test_script.js', 'accessible.html', 'frame.js'],
            },
            files={
                'image.png': IMAGE,
                'test_script.js': 'globalThis.scriptRan = true;',
                'accessible.html': FRAME_PAGE,
                **FRAME_FILES,
            })
        extension.startup()
        base = f'chrome-extension://{extension.id}'

        # The resources load in a window that isn't private.
        tab = self.open_tab(URL)
        self.is_(load_element(tab, 'img', f'{base}/image.png'), True, 'Image was loaded')
        self.browser.close_target(tab)

        pb_extension = self.load_extension(
            incognito_override='spanning',
            manifest={'permissions': ['tabs']},
            background=JS('''function background() {
      let window;
      browser.test.onMessage.addListener(async (msg, url) => {
        if (msg == "start") {
          window = await browser.windows.create({ url, incognito: true });
        }
        if (msg == "close") {
          await browser.windows.remove(window.id);
        }
        browser.test.sendMessage(`${msg}:done`);
      });
    }'''))
        pb_extension.startup()
        pb_extension.send_message('start', URL)
        pb_extension.await_message('start:done')

        page = Page(wait_for(lambda: next((target for target in self.browser.targets()
                                           if target['url'] == URL), None),
                             what='the private window'))
        try:
            wait_for(lambda: page.eval('document.readyState == "complete"'), what='the page to load')
            self.is_(load_element(page, 'img', f'{base}/image.png'), False, 'Image was blocked')
            self.is_(load_element(page, 'script', f'{base}/test_script.js'), False,
                     'Script was blocked')
            self.is_(page.eval('typeof scriptRan'), 'undefined', "The script didn't run")
            self.is_(load_frame(page, f'{base}/accessible.html'), None, 'Frame was blocked')
        finally:
            page.close()

        pb_extension.send_message('close')
        pb_extension.await_message('close:done')

        extension.unload()
        pb_extension.unload()
