"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_web_accessible_resources.js.

The page loads the add-on's image and script itself (head_webAccessible.py).
The two files that the page's CSP rejects come from its securitypolicyviolation
events, where Firefox's test asks its observer service.
"""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import HTML
from firefox.head_webAccessible import IMAGE, LOADER, load_element


class WebAccessibleResourcesTest(FirefoxTest):
    hosts = ('example.com', 'example.org')
    routes = {
        '/data/file_csp.html': (200, {**HTML, 'Content-Security-Policy': "default-src 'self'"}, b'''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
<script src="page.js"></script>
</head>
<body>

<div id="test">Sample text</div>
<img id="bad-image" src="http://example.org/data/file_image_bad.png">
<script id="bad-script" src="http://example.org/data/file_script_bad.js"></script>

</body>
</html>
'''),
        '/data/page.js': (200, {'Content-Type': 'text/javascript'}, (LOADER + '''
globalThis.blocked = [];
document.addEventListener("securitypolicyviolation", event => {
  blocked.push(event.blockedURI);
});
window.addEventListener("message", event => {
  globalThis.received = event.data;
});
''').encode()),
    }

    def test_01_web_accessible_resources_csp(self):
        extension = self.load_extension(
            manifest={'web_accessible_resources': ['image.png', 'test_script.js']},
            files={
                'test_script.js': JS(r'''  function testScript() {
    window.postMessage("test-script-loaded", "*");
  }'''),
                'image.png': IMAGE,
            })
        extension.startup()

        page = self.open_tab('http://example.com/data/file_csp.html')
        base = f'chrome-extension://{extension.id}'
        self.is_(load_element(page, 'img', f'{base}/image.png'), True, 'Image was loaded')
        self.is_(load_element(page, 'script', f'{base}/test_script.js'), True, 'Script was loaded')
        self.is_(page.eval('new Promise(resolve => setTimeout(() => resolve(received), 100))'),
                 'test-script-loaded', 'The script ran')

        self.is_(sorted(page.eval('blocked')), [
            'http://example.org/data/file_image_bad.png',
            'http://example.org/data/file_script_bad.js',
        ], 'Two items were rejected by CSP')

        self.browser.close_target(page)
        extension.unload()
