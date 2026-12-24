"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_integritypolicy.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import HTML


class ContentScriptIntegrityPolicyTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/dummy': (200, {**HTML, 'Integrity-Policy': 'blocked-destinations=(script)'},
                   b'<!DOCTYPE html><html></html>'),
        '/script.js': (200, {'Content-Type': 'application/javascript'}, b'() => {}'),
    }

    def test_contentscript_integrity_policy(self):
        extension = self.load_extension(
            manifest={'content_scripts': [{
                'matches': ['http://example.com/dummy'],
                'run_at': 'document_idle',
                'js': ['content_script.js'],
            }]},
            files={'content_script.js': JS('''() => {
        const script = document.createElement("script");
        script.onload = () => browser.test.sendMessage("script-loaded", true);
        script.onerror = () => browser.test.sendMessage("script-loaded", false);

        script.src = "http://example.com/script.js";
        document.body.appendChild(script);
      }''')})
        extension.startup()
        page = self.open_tab('http://example.com/dummy')
        self.assertFalse(page.eval('''new Promise(resolve => {
          const script = document.createElement("script");
          script.onload = () => resolve(true);
          script.onerror = () => resolve(false);
          script.src = "http://example.com/script.js";
          document.body.appendChild(script);
        })'''), 'script loading is blocked by integrity policy for the page itself')
        self.assertTrue(extension.await_message('script-loaded'),
                        'Content script should load the script despite integrity policy blocking scripts')
        extension.unload()
        self.browser.close_target(page)
