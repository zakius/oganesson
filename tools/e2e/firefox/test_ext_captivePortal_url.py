"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_captivePortal_url.js.

The add-on's code is Firefox's, as it is. The pref captivedetect.canonicalURL
is the user's server for the browser's traffic (head_captivePortal.py). None is
set by default, and the browser makes no check then, so the default URL is
empty, where Firefox's is Mozilla's server. The connectivity check, off by
default, is on here: with it off the URL stays empty with a server too."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_captivePortal import set_server


class CaptivePortalUrlTest(FirefoxTest):
    prefs = {'helium': {'services': {'schema_version': 2, 'connectivity_check': True}}}

    def test_01_url_get_without_set(self):
        extension = self.load_extension(
            background=JS('''async function background() {
    browser.captivePortal.canonicalURL.onChange.addListener(details => {
      browser.test.sendMessage("url", details);
    });
    let url = await browser.captivePortal.canonicalURL.get({});
    browser.test.sendMessage("url", url);
  }'''),
            manifest={
                'permissions': ['captivePortal'],
            })

        extension.startup()
        url = extension.await_message('url')
        self.assertEqual(url['value'], '',
                         'The canonicalURL setting has the expected value.')
        self.assertEqual(url['levelOfControl'], 'not_controllable',
                         'The canonicalURL setting has the expected levelOfControl.')

        set_server(self, 'https://example.com')
        url = extension.await_message('url')
        self.assertEqual(url['value'], 'http://example.com/connectivitycheck',
                         'The canonicalURL setting has the expected value.')
        self.assertEqual(url['levelOfControl'], 'not_controllable',
                         'The canonicalURL setting has the expected levelOfControl.')

        extension.unload()
