"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_dnr_upgradeScheme.html.

The add-on's code is Firefox's, as it is. mochitest's hosts are local servers
here, http and https (head_mochitest.py). The page that fetches from outside
the add-on is a tab of its own here, where Firefox's is a frame.
"""

import json

from firefox.head_mochitest import MochitestTest

# This test is not a xpcshell test, because we want to test upgrades to https,
# and HttpServer helper does not support https (bug 1742061).
URLS = {
    'MATCHING_HTTP_URL': 'http://example.com/tests/toolkit/components/extensions/test/mochitest/file_sample.txt',
    'UPGRADED_HTTPS_URL': 'https://example.com/tests/toolkit/components/extensions/test/mochitest/file_sample.txt',
    'NON_MATCHING_HTTP_URL': 'http://example.net/tests/toolkit/components/extensions/test/mochitest/file_sample.txt',
}


class DnrUpgradeSchemeTest(MochitestTest):

    # Tests that the upgradeScheme action works as expected:
    # - http should be upgraded to https
    # - after the https upgrade the request should happen instead of being stuck
    #   in a upgrade redirect loop.
    def test_01_upgradeScheme_with_dnr(self):
        background = '''async function background({ MATCHING_HTTP_URL, UPGRADED_HTTPS_URL, NON_MATCHING_HTTP_URL }) {
    await browser.declarativeNetRequest.updateSessionRules({
      addRules: [{ id: 1, condition: { requestDomains: ["example.com"] }, action: { type: "upgradeScheme" } }],
    });

    let sanityCheckResponse = await fetch(NON_MATCHING_HTTP_URL);
    browser.test.assertEq(
      NON_MATCHING_HTTP_URL,
      sanityCheckResponse.url,
      "non-matching request should not be upgraded"
    );

    let res = await fetch(MATCHING_HTTP_URL);
    browser.test.assertEq(
      UPGRADED_HTTPS_URL,
      res.url,
      "upgradeScheme should have upgraded to https"
    );
    // Server adds "Access-Control-Allow-Origin: *" to file_sample.txt, so
    // we should be able to read the response despite no host_permissions.
    browser.test.assertEq("Sample", await res.text(), "read body with CORS");

    browser.test.sendMessage("dnr_registered");
  }'''

        extension = self.load_extension(
            allow_insecure_requests=True,
            background=f'({background})({json.dumps(URLS)})',
            manifest={
                'manifest_version': 3,
                # Note: host_permissions missing. upgradeScheme should not need it.
                'permissions': ['declarativeNetRequest'],
            })
        extension.startup()
        extension.await_message('dnr_registered')

        # Requests made from outside the extension should be upgraded by its DNR
        # rule too.
        content_page = self.open_tab(URLS['NON_MATCHING_HTTP_URL'])
        sanity_check_result, result = content_page.eval(f'''(async () => {{
            const results = [];
            for (const url of {json.dumps([URLS['NON_MATCHING_HTTP_URL'], URLS['MATCHING_HTTP_URL']])}) {{
                const response = await fetch(url);
                results.push({{url: response.url, status: response.status}});
                // Verify that the body can be read, just in case.
                await response.text();
            }}
            return results;
        }})()''')
        self.browser.close_target(content_page)

        self.is_(result['status'], 200, 'Correct HTTP status')
        self.is_(result['url'], URLS['UPGRADED_HTTPS_URL'], 'upgradeScheme action upgraded HTTP to HTTPS')

        self.is_(sanity_check_result['status'], 200, 'Correct HTTP status')
        self.is_(sanity_check_result['url'], URLS['NON_MATCHING_HTTP_URL'], 'Non-matching request not upgraded to HTTPS')

        extension.unload()
