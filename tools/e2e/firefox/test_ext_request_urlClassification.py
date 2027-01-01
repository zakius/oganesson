"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_request_urlClassification.html.

Keep Firefox's tracker and non-tracker URLs, for both proxy and webRequest.
Firefox's tracker lists aren't here, so no request is a tracker: both lists of
the classification are there and empty, where Firefox's test expects "tracking"
for the URLs in its test list. Firefox turned the field off by default on
2026-12-16, ahead of its removal (bug 2089613), and its test turns it on. Report
a missing classification to browser.test before dereferencing it, so that a
thrown listener exception cannot go unnoticed. Left out the
UrlClassifierTestUtils setup and cleanup. The check that UrlClassificationFlags
is undefined is from Firefox's test_ext_webRequest_urlclassification.js."""

import json

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import DUMMY, html
from firefox.head_mochitest import DIR

THIRD_PARTY = f'http://mochi.test:8888{DIR}/file_third_party.html?domain='
REDIRECT = f'mochi.test:8888{DIR}/redirect_to.sjs?http://another-tracking.example.net'
TARGET = f'http://another-tracking.example.net{DIR}/file_image_bad.png'


class RequestUrlClassificationTest(FirefoxTest):
    hosts = ('mochi.test', 'tracking.example.org', 'another-tracking.example.net', 'example.net')
    routes = {
        '/': DUMMY,
        f'{DIR}/file_third_party.html': html('''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
</head>
<body>

<script>

"use strict"

let url = new URL(location);
let img = new Image();
img.src = `http://${url.searchParams.get("domain")}/tests/toolkit/components/extensions/test/mochitest/file_image_bad.png`;
document.body.appendChild(img);

</script>

</body>
</html>'''),
        f'{DIR}/redirect_to.sjs': (302, {'Location': TARGET}, b''),
        f'{DIR}/file_image_bad.png': (200, {'Content-Type': 'image/png'}, b'bad image'),
    }

    def test_url_classification(self):
        redirect = {
            'TOP_URL': THIRD_PARTY + REDIRECT,
            'EMBEDDED_PRE_REDIRECT_URL': f'http://mochi.test:8888{DIR}/redirect_to.sjs?{TARGET}',
            'REDIRECT_TARGET': TARGET,
        }
        extension = self.load_extension(
            manifest={
                'description': json.dumps({'REDIRECT_TEST': redirect}),
                'permissions': ['webRequest', 'webRequestBlocking', 'proxy', '<all_urls>'],
            },
            background=JS('''function () {
      const { REDIRECT_TEST } = JSON.parse(browser.runtime.getManifest().description);
      browser.test.assertEq(browser.webRequest.UrlClassificationFlags, undefined, "no UrlClassificationFlags");
      let expected = {
        "http://tracking.example.org/": { thirdParty: false, },
        "http://mochi.test:8888/tests/toolkit/components/extensions/test/mochitest/file_third_party.html?domain=tracking.example.org": { thirdParty: false, },
        "http://tracking.example.org/tests/toolkit/components/extensions/test/mochitest/file_image_bad.png": { thirdParty: true, },
        "http://mochi.test:8888/tests/toolkit/components/extensions/test/mochitest/file_third_party.html?domain=example.net": { thirdParty: false, },
        "http://example.net/tests/toolkit/components/extensions/test/mochitest/file_image_bad.png": { thirdParty: true, },
        [REDIRECT_TEST.TOP_URL]: { thirdParty: false, },
        [REDIRECT_TEST.EMBEDDED_PRE_REDIRECT_URL]: { thirdParty: false, },
        [REDIRECT_TEST.REDIRECT_TARGET]: { thirdParty: true, },
      };
      function testRequest(details) {
        // Speculative connections have no channel, so they are never classified.
        if (details.type === "speculative") {
          return false;
        }
        let expect = expected[details.url];
        if (expect) {
          browser.test.assertTrue(!!details.urlClassification, "Expected URL classification");
          if (!details.urlClassification) {
            return false;
          }
          browser.test.assertEq(details.urlClassification.firstParty.length, 0, "not tracking firstParty");
          browser.test.assertEq(details.urlClassification.thirdParty.length, 0, "not tracking thirdParty");

          browser.test.assertEq(details.thirdParty, expect.thirdParty, "3rd party flag matches");
          return true;
        }
        return false;
      }

      const urls = [
        "http://mochi.test/tests/*",
        "http://tracking.example.org/*",
        "http://another-tracking.example.net/*",
        "http://example.net/*",
      ];
      browser.proxy.onRequest.addListener(details => {
        browser.test.log(`proxy.onRequest ${JSON.stringify(details)}`);
        testRequest(details);
      }, {urls});
      browser.webRequest.onBeforeRequest.addListener(async (details) => {
        browser.test.log(`webRequest.onBeforeRequest ${JSON.stringify(details)}`);
        testRequest(details);
      }, {urls}, ["blocking"]);
      browser.webRequest.onCompleted.addListener(async (details) => {
        browser.test.log(`webRequest.onCompleted ${JSON.stringify(details)}`);
        if (testRequest(details)) {
          browser.test.sendMessage("classification", details.url);
        }
      }, {urls});
    }'''))
        extension.startup()
        for domain in (None, 'tracking.example.org', 'example.net', REDIRECT):
            url = THIRD_PARTY + domain if domain else 'http://tracking.example.org/'
            tab = self.open_tab(url)
            self.assertEqual(extension.await_message('classification'), url)
            if domain:
                image = TARGET if domain == REDIRECT else f'http://{domain}{DIR}/file_image_bad.png'
                self.assertEqual(extension.await_message('classification'), image)
            self.browser.close_target(tab)
        extension.unload()
