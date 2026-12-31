"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_webrequest_getSecurityInfo.html.

The add-on's code is Firefox's, but for two properties of the result: Chromium
doesn't tell whether a host's keys are pinned (hpkp) or whether the host's
address came over a private DNS (usedPrivateDns), so getSecurityInfo() leaves
them out. mochitest's hosts are local servers here (head_mochitest.py).

Left out: test_getSecurityInfo_without_permission. Its add-on is Manifest V3,
which has no blocking webRequest here yet, and it takes back a host permission
of its manifest, which permissions.remove() refuses.
"""

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest


class WebRequestGetSecurityInfoTest(MochitestTest):
    valid_certificate = True

    def test_01_getSecurityInfo(self):
        self.check_security_info({
            'permissions': ['webRequest', 'webRequestBlocking', '*://example.org/*'],
        })

    def test_01_getSecurityInfo_mv3(self):
        """Not in Firefox's test."""
        self.check_security_info({
            'manifest_version': 3,
            'permissions': ['webRequest', 'webRequestBlocking'],
            'host_permissions': ['*://example.org/*'],
        })

    def check_security_info(self, manifest):
        extension = self.load_extension(
            manifest=manifest,
            background=JS(r'''async function background() {
      const url = "https://example.org/tests/toolkit/components/extensions/test/mochitest/file_sample.html";

      let tab;
      browser.webRequest.onHeadersReceived.addListener(async details => {
        const securityInfo = await browser.webRequest.getSecurityInfo(
          details.requestId
        );

        // Some properties have dynamic values so let's take them out of the
        // `securityInfo` object before asserting all the other props with deep
        // equality.
        const {
          cipherSuite,
          secretKeyLength,
          keaGroupName,
          signatureSchemeName,
          protocolVersion,
          certificates,
          ...otherProps
        } = securityInfo;

        browser.test.assertTrue(cipherSuite.length, "expected cipher suite");
        browser.test.assertTrue(
          Number.isInteger(secretKeyLength),
          "expected secret key length"
        );
        browser.test.assertTrue(
          keaGroupName.length,
          "expected kea group name"
        );
        browser.test.assertTrue(
          signatureSchemeName.length,
          "expected signature scheme name"
        );
        browser.test.assertTrue(
          protocolVersion.length,
          "expected protocol version"
        );
        browser.test.assertTrue(
          Array.isArray(certificates),
          "expected an array of certificates"
        );

        browser.test.assertDeepEq({
          state: "secure",
          isExtendedValidation: false,
          certificateTransparencyStatus: "not_applicable",
          hsts: false,
          usedEch: false,
          usedDelegatedCredentials: false,
          usedOcsp: false,
        }, otherProps, "expected security info");

        await browser.tabs.remove(tab.id);
        browser.test.notifyPass("success");
      }, { urls: [url] } , ["blocking"]);

      tab = await browser.tabs.create({ url });
    }'''))
        extension.startup()

        extension.await_finish('success')

        extension.unload()
