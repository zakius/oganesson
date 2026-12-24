"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_webrequest_errors.html.

The add-on's code is Firefox's, as it is. Firefox's server has a certificate
that breaks the host's pinning, one of mozilla.org's test pins; here it is one
that no authority signed, and so the start of Firefox's sentence is another
one."""

import json
import tempfile
from pathlib import Path

from extension_test_utils import JS, FirefoxTest
from harness import Server
from test_browser_traffic import certificate

HOST = 'badchain.include-subdomains.pinning.example.com'


class WebRequestErrorsTest(FirefoxTest):

    @classmethod
    def setUpClass(cls):
        folder = Path(tempfile.mkdtemp(prefix='oganesson-https-'))
        cls.https = Server({'/': (200, {}, b'ok')}, tls=certificate(folder, HOST))
        cls.host_rules = (f'MAP {HOST} 127.0.0.1:{cls.https.port}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.https.stop()

    def check_connection_refused(self, url, expected_error):
        extension = self.load_extension(
            manifest={
                'permissions': ['webRequest', 'tabs', f'*://{HOST}/*'],
            },
            background=JS(r'''async function background(url, expectedError) {
    browser.test.log(`background url is ${url}`);
    browser.webRequest.onErrorOccurred.addListener(details => {
      if (details.url != url) {
        return;
      }
      browser.test.assertTrue(details.error.startsWith(expectedError), "error correct");
      browser.test.sendMessage("onErrorOccurred");
    }, {urls: ["<all_urls>"]});

    let tabId;
    browser.test.onMessage.addListener(async () => {
      await browser.tabs.remove(tabId);
      browser.test.sendMessage("done");
    });

    let tab = await browser.tabs.create({url});
    tabId = tab.id;
  }''',
                          json.dumps(url), json.dumps(expected_error)))
        extension.startup()

        extension.await_message('onErrorOccurred')
        extension.send_message('close-tab')
        extension.await_message('done')
        extension.unload()

    def test_01_bad_cert(self):
        self.check_connection_refused(f'https://{HOST}/',
                                      'Peer’s Certificate issuer is not recognized.')
