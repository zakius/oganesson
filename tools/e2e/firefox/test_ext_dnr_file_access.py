"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_dnr_file_access.js.

The add-on's code is Firefox's, as it is.
"""

from extension_test_utils import JS, FirefoxTest


class DnrFileAccessTest(FirefoxTest):

    def check_dnr_with_file_initiator(self, has_file_permissions):
        host_permissions = ['http://example.com/*']
        if has_file_permissions:
            host_permissions.append('file:///*')
        extension = self.load_extension(
            manifest={
                'permissions': ['declarativeNetRequest', 'declarativeNetRequestFeedback'],
                'host_permissions': host_permissions,
            },
            background=JS('''async () => {
      const hasFilePermissions = await browser.permissions.contains({
        origins: ["file:///*"],
      });
      const dnr = browser.declarativeNetRequest;
      await dnr.updateSessionRules({
        addRules: [
          {
            id: 1,
            condition: { excludedResourceTypes: [] },
            // "allow" action does not require permissions because of the
            // "declarativeNetRequest" permission, which enables actions such
            // as "block" and "allow" without host permissions.
            action: { type: "allow" },
          },
          {
            id: 2,
            priority: 2,
            condition: { excludedResourceTypes: [] },
            // "modifyHeaders" action requires host permissions to the request
            // URL and the initiator (with exceptions, see below).
            action: {
              type: "modifyHeaders",
              responseHeaders: [{ operation: "set", header: "x", value: "y" }],
            },
          },
        ],
      });

      async function testMatchesRequest(request, ruleIds, description) {
        browser.test.assertDeepEq(
          ruleIds,
          (await dnr.testMatchOutcome(request)).matchedRules.map(m => m.ruleId),
          description
        );
      }

      const url = "http://example.com/";
      if (hasFilePermissions) {
        await testMatchesRequest(
          { url, initiator: "file:///tmp", type: "other" },
          [1, 2],
          "Can modify requests from file:-initiator, with permission"
        );
      } else {
        await testMatchesRequest(
          { url, initiator: "file:///tmp", type: "other" },
          [1],
          "Cannot modify requests from file:-initiator, without permission"
        );
      }

      // main_frame/sub_frame are exempt from initiator checks by design, for
      // context see: https://bugzilla.mozilla.org/show_bug.cgi?id=1825824#c2
      await testMatchesRequest(
        { url, initiator: "file:///tmp", type: "main_frame" },
        [1, 2],
        "Can match requests from file:-initiator for main_frame requests"
      );
      await testMatchesRequest(
        { url, initiator: "file:///tmp", type: "sub_frame" },
        [1, 2],
        "Can match requests from file:-initiator for sub_frame requests"
      );

      // Regardless of initiator, file:-requests themselves cannot be matched by
      // DNR, both by design and in its implementation, which is only hooked up
      // to http(s) requests via NetworkIntegration.startDNREvaluation.
      await testMatchesRequest(
        { url: "file:///", initiator: "file:///tmp", type: "sub_frame" },
        [],
        "Cannot match file:-requests from file."
      );
      await testMatchesRequest(
        { url: "file:///", type: "sub_frame" },
        [],
        "Cannot match file:-requests from file."
      );
      browser.test.notifyPass();
    }'''))
        extension.startup()
        extension.await_finish()
        extension.unload()

    def test_01_dnr_without_file_permissions(self):
        self.check_dnr_with_file_initiator(False)

    def test_02_dnr_with_file_permissions(self):
        self.check_dnr_with_file_initiator(True)
