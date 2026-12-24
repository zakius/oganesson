"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_chrome_ext_contentscript_data_uri.html.

The add-ons' code is Firefox's, as it is. The test reads the styles through
DevTools, and opens the add-on's page in a new tab."""

from extension_test_utils import JS, FirefoxTest

STYLE = '''(() => {
  const {color, backgroundColor} = getComputedStyle(document.body);
  return {text: document.body.textContent.trim(), color, backgroundColor};
})()'''


class ContentScriptDataUriTest(FirefoxTest):

    def check_unmodified(self, page, frame_id, text):
        world = page.call('Page.createIsolatedWorld', frameId=frame_id)
        style = page.call('Runtime.evaluate', expression=STYLE, returnByValue=True,
                          contextId=world['executionContextId'])['result']['value']
        self.assertEqual(style, {'text': text, 'color': 'rgb(0, 0, 0)',
                                 'backgroundColor': 'rgba(0, 0, 0, 0)'},
                         'text color and background are unmodified')

    def test_contentscript_data_uri(self):
        target = self.load_extension(
            files={'page.html': '''<!DOCTYPE html>
        <meta charset="utf-8">
        <iframe id="inherited" src="data:text/html;charset=utf-8,inherited"></iframe>
      '''},
            background=JS('''() => {
      browser.test.sendMessage("page", browser.runtime.getURL("page.html"));
    }'''))
        scripts = self.load_extension(
            manifest={
                'permissions': ['webNavigation'],
                'content_scripts': [{
                    'all_frames': True,
                    'matches': ['<all_urls>'],
                    'run_at': 'document_start',
                    'css': ['all_urls.css'],
                    'js': ['all_urls.js'],
                }],
            },
            files={
                'all_urls.css': '''
        body { background: yellow; }
''',
                'all_urls.js': JS('''function() {
        document.body.style.color = "red";
        browser.test.assertTrue(location.protocol !== "data:",
                                `Matched document not a data URI: ${location.href}`);
      }'''),
            },
            background=JS('''() => {
      browser.webNavigation.onCompleted.addListener(({url, frameId}) => {
        browser.test.log(`Document loading complete: ${url}`);
        if (frameId === 0) {
          browser.test.sendMessage("tab-ready", url);
        }
      });
    }'''))
        target.startup()
        scripts.startup()

        # Test extension page with a data: iframe.
        url = target.await_message('page')
        page = self.open_tab(url)
        self.assertEqual(scripts.await_message('tab-ready'), url,
                         'Extension page loaded into a tab')
        frame = page.call('Page.getFrameTree')['frameTree']['childFrames'][0]['frame']
        self.check_unmodified(page, frame['id'], 'inherited')

        # Test extension tab navigated to a data: URI.
        data = 'data:text/html;charset=utf-8,also-inherits'
        page.call('Page.navigate', url=data)
        self.assertEqual(scripts.await_message('tab-ready'), data,
                         'Extension tab navigated to a data: URI')
        frame = page.call('Page.getFrameTree')['frameTree']['frame']
        self.check_unmodified(page, frame['id'], 'also-inherits')

        self.browser.close_target(page)
        target.unload()
        scripts.unload()
