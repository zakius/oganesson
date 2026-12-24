"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_contentscript_securecontext.html.

The add-ons' code is Firefox's, but for its look at the page through
wrappedJSObject: the test reads the page's value through DevTools. Left out:
- the getCoalescedEvents tasks: Chromium has it in secure contexts only, for
  content scripts too;
- the tasks with a frame of the add-on in an insecure page: an add-on's page is
  a secure context there in Chromium;
- the second run of the CryptoKey task: it differs only by a Firefox pref."""

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest


class ContentScriptSecureContextTest(MochitestTest):

    def run_content_script(self, url, script):
        """Runs `script` in a new tab at `url`, and returns the tab."""
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': [url], 'js': ['content_script.js']}]},
            files={'content_script.js': script})
        extension.startup()
        page = self.open_tab(url)
        self.addCleanup(self.browser.close_target, page)
        extension.await_message('done')
        extension.unload()
        return page

    def test_contentscript_crypto_in_non_secure_context(self):
        page = self.run_content_script('http://example.org/', JS('''() => {
          // Make sure we're testing a non-secure context
          browser.test.assertEq(window.isSecureContext, false, "window.isSecureContext === false")

          // Make sure our content script can't access window.crypto.randomUUID in non-secure context
          browser.test.assertEq(typeof window.crypto.randomUUID, "undefined", "Content script can't access window.crypto.randomUUID in non-secure context")

          browser.test.sendMessage("done");
        }'''))
        self.assertEqual(page.eval('typeof window.crypto.randomUUID'), 'undefined',
                         "Page can't access window.crypto.randomUUID in non-secure context")

    def test_contentscript_structured_clone_crypto_key(self):
        self.run_content_script('https://example.org/', JS('''async () => {
          browser.test.assertEq(window.isSecureContext, true, "window.isSecureContext === true");

          let key = await window.crypto.subtle.generateKey(
            { name: "AES-CBC", length: 128 },
            false,
            ["encrypt"]
          );
          let clone;
          try {
            clone = structuredClone(key);
          } catch (e) {
            browser.test.fail(`structuredClone(CryptoKey) threw: ${e}`);
          }
          browser.test.assertEq(Object.prototype.toString.call(clone), "[object CryptoKey]", "Content script can structuredClone a CryptoKey in a secure context");

          browser.test.sendMessage("done");
        }'''))
