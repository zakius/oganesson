"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_chrome_ext_contentscript_unrecognizedprop_warning.html.

The add-on's code is Firefox's, as it is. The warning is one of the add-on's
install warnings, which chrome://extensions shows."""

from extension_test_utils import JS
from firefox.head_mochitest import DIR, MochitestTest


class ContentScriptUnrecognizedPropWarningTest(MochitestTest):

    def test_contentscript(self):
        extension = self.load_extension(
            manifest={'content_scripts': [{
                'matches': ['http://mochi.test/*/file_sample.html'],
                'js': ['content_script.js'],
                'run_at': 'document_idle',
                'unrecognized_property': 'with-a-random-value',
            }]},
            background=JS('''function background() {
    browser.runtime.onMessage.addListener(async (msg) => {
      if (msg == "loaded") {
        // NOTE: we're removing the tab from here because doing a win.close()
        // from the chrome test code is raising a "TypeError: can't access
        // dead object" exception.
        let tabs = await browser.tabs.query({active: true, currentWindow: true});
        await browser.tabs.remove(tabs[0].id);

        browser.test.notifyPass("content-script-loaded");
      }
    });
  }'''),
            files={'content_script.js': JS('''function contentScript() {
    chrome.runtime.sendMessage("loaded");
  }''')})
        extension.startup()

        # The add-on closes the tab.
        self.browser.new_tab(f'http://mochi.test:8888{DIR}/file_sample.html')
        extension.await_finish('content-script-loaded')

        self.assertEqual(self.browser.install_warnings(extension.id), [
            'Reading manifest: Warning processing content_scripts.0.unrecognized_property: '
            'An unexpected property was found in the WebExtension manifest.'])
        extension.unload()
