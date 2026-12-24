"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_dnr_api.js.

The add-ons' code is Firefox's, as it is. withHandlingUserInput() is
send_message_with_user_input(): the message comes with a user gesture, and the
user allows the prompt of permissions.request(), if one shows, where Firefox's
test has its prompts off.

Firefox's prefs extensions.dnr.enabled and extensions.dnr.feedback don't exist
here. The port runs every task as with both on, and leaves out the three that
turn one off: extensions_dnr_enabled_pref_disabled_dnr_feature,
dnr_feedback_apis_disabled_by_default and
declarativeNetRequestFeedback_without_feature.

Two limits are Chromium's: an add-on may have 30000 dynamic rules and 50
enabled static rulesets, where Firefox allows 5000 and 20.
"""

import json

from extension_test_utils import JS, FirefoxTest

# The limits of Firefox's ExtensionDNRLimits.sys.mjs at their default, but for
# the two that the docstring names.
EXTENSION_DNR_LIMITS = {
    'GUARANTEED_MINIMUM_STATIC_RULES': 30000,
    'MAX_NUMBER_OF_STATIC_RULESETS': 100,
    'MAX_NUMBER_OF_ENABLED_STATIC_RULESETS': 50,
    'MAX_NUMBER_OF_DISABLED_STATIC_RULES': 5000,
    'MAX_NUMBER_OF_DYNAMIC_RULES': 30000,
    'MAX_NUMBER_OF_SESSION_RULES': 5000,
    'MAX_NUMBER_OF_REGEX_RULES': 1000,
}


class DnrApiTest(FirefoxTest):

    def check_availability(self, test_expectations, manifest):
        background = '''async function background(testExpectations) {
    let {
      // declarativeNetRequest should be available if "declarativeNetRequest" or
      // "declarativeNetRequestWithHostAccess" permission is requested.
      //  (and always unavailable when "extensions.dnr.enabled" pref is false)
      declarativeNetRequest_available = false,
      // testMatchOutcome is available when the "declarativeNetRequestFeedback"
      // permission is granted AND the "extensions.dnr.feedback" pref is true.
      //  (and always unavailable when "extensions.dnr.enabled" pref is false)
      // testMatchOutcome_available: true - permission granted + pref true.
      // testMatchOutcome_available: false - no permission, pref doesn't matter.
      // testMatchOutcome_available: kTestMatchOutcomeNotAllowed - permission
      //   granted, but pref is false.
      testMatchOutcome_available = false,
    } = testExpectations;
    browser.test.assertEq(
      declarativeNetRequest_available,
      !!browser.declarativeNetRequest,
      "declarativeNetRequest API namespace availability"
    );

    // Dummy param for testMatchOutcome:
    const dummyRequest = { url: "https://example.com/", type: "other" };

    if (!testMatchOutcome_available) {
      browser.test.assertEq(
        undefined,
        browser.declarativeNetRequest?.testMatchOutcome,
        "declarativeNetRequest.testMatchOutcome availability"
      );
    } else if (testMatchOutcome_available === "kTestMatchOutcomeNotAllowed") {
      await browser.test.assertRejects(
        browser.declarativeNetRequest.testMatchOutcome(dummyRequest),
        `declarativeNetRequest.testMatchOutcome is only available when the "extensions.dnr.feedback" preference is set to true.`,
        "declarativeNetRequest.testMatchOutcome is unavailable"
      );
    } else {
      browser.test.assertDeepEq(
        { matchedRules: [] },
        await browser.declarativeNetRequest.testMatchOutcome(dummyRequest),
        "declarativeNetRequest.testMatchOutcome is available"
      );
    }
    browser.test.sendMessage("done");
  }'''
        extension = self.load_extension(
            manifest={'manifest_version': 3, **manifest},
            background=f'({background})({json.dumps(test_expectations)});')
        extension.startup()
        extension.await_message('done')
        extension.unload()

    def test_01_dnr_available_in_mv2(self):
        self.check_availability(
            test_expectations={
                'declarativeNetRequest_available': True,
                'testMatchOutcome_available': True,
            },
            manifest={
                'manifest_version': 2,
                'permissions': [
                    'declarativeNetRequest',
                    'declarativeNetRequestFeedback',
                    'declarativeNetRequestWithHostAccess',
                ],
            })

    def test_02_with_declarativeNetRequest_permission(self):
        self.check_availability(
            test_expectations={
                'declarativeNetRequest_available': True,
                # feature allowed, but missing declarativeNetRequestFeedback:
                'testMatchOutcome_available': False,
            },
            manifest={'permissions': ['declarativeNetRequest']})

    def test_03_with_declarativeNetRequestWithHostAccess_permission(self):
        self.check_availability(
            test_expectations={
                'declarativeNetRequest_available': True,
                # feature allowed, but missing declarativeNetRequestFeedback:
                'testMatchOutcome_available': False,
            },
            manifest={'permissions': ['declarativeNetRequestWithHostAccess']})

    def test_04_with_all_declarativeNetRequest_permissions(self):
        self.check_availability(
            test_expectations={
                'declarativeNetRequest_available': True,
                # feature allowed, but missing declarativeNetRequestFeedback:
                'testMatchOutcome_available': False,
            },
            manifest={
                'permissions': ['declarativeNetRequest', 'declarativeNetRequestWithHostAccess'],
            })

    def test_05_no_declarativeNetRequest_permission(self):
        self.check_availability(
            test_expectations={
                # Just declarativeNetRequestFeedback should not unlock the API.
                'declarativeNetRequest_available': False,
            },
            manifest={'permissions': ['declarativeNetRequestFeedback']})

    def test_06_with_declarativeNetRequestFeedback_permission(self):
        self.check_availability(
            test_expectations={
                'declarativeNetRequest_available': True,
                # feature allowed, and all permissions specified:
                'testMatchOutcome_available': True,
            },
            manifest={'permissions': ['declarativeNetRequest', 'declarativeNetRequestFeedback']})

    def test_07_declarativeNetRequestFeedback_is_optional(self):
        background = JS('''async function background() {
      async function assertTestMatchOutcomeEnabled(expected, description) {
        let enabled;
        try {
          // testAvailability already checks the errors etc, so here we only
          // care about the method working vs not working.
          await browser.declarativeNetRequest.testMatchOutcome({
            url: "https://example.com/",
            type: "other",
          });
          enabled = true;
        } catch (e) {
          enabled = false;
        }
        browser.test.assertEq(expected, enabled, description);
      }

      await assertTestMatchOutcomeEnabled(false, "disabled when not granted");

      await new Promise(resolve => {
        // browser.test.withHandlingUserInput would have been simpler, but due
        // to bug 1598804 it cannot be used.
        browser.test.onMessage.addListener(async msg => {
          browser.test.assertEq("withHandlingUserInput_ok", msg, "Resuming");
          await browser.permissions.request({
            permissions: ["declarativeNetRequestFeedback"],
          });
          browser.test.sendMessage("withHandlingUserInput_done");
          resolve();
        });
        browser.test.sendMessage("withHandlingUserInput_wanted");
      });

      await assertTestMatchOutcomeEnabled(true, "enabled by permission");

      await browser.permissions.remove({
        permissions: ["declarativeNetRequestFeedback"],
      });
      await assertTestMatchOutcomeEnabled(false, "disabled after perm removal");

      browser.test.sendMessage("done");
    }''')
        extension = self.load_extension(
            background=background,
            manifest={
                'manifest_version': 3,
                'permissions': ['declarativeNetRequestWithHostAccess'],
                'optional_permissions': ['declarativeNetRequestFeedback'],
            })
        extension.startup()
        extension.await_message('withHandlingUserInput_wanted')
        self.send_message_with_user_input(
            extension, 'withHandlingUserInput_done', 'withHandlingUserInput_ok')
        extension.await_message('done')
        extension.unload()

    def test_08_dnr_limits_namespace_properties(self):
        extension = self.load_extension(
            manifest={'manifest_version': 3, 'permissions': ['declarativeNetRequest']},
            background=JS('''function background() {
      browser.test.assertEq(
        "_dynamic",
        browser.declarativeNetRequest.DYNAMIC_RULESET_ID,
        "Value of DYNAMIC_RULESET_ID constant"
      );
      browser.test.assertEq(
        "_session",
        browser.declarativeNetRequest.SESSION_RULESET_ID,
        "Value of SESSION_RULESET_ID constant"
      );
      const {
        GUARANTEED_MINIMUM_STATIC_RULES,
        MAX_NUMBER_OF_STATIC_RULESETS,
        MAX_NUMBER_OF_ENABLED_STATIC_RULESETS,
        MAX_NUMBER_OF_DISABLED_STATIC_RULES,
        MAX_NUMBER_OF_DYNAMIC_AND_SESSION_RULES,
        MAX_NUMBER_OF_DYNAMIC_RULES,
        MAX_NUMBER_OF_SESSION_RULES,
        MAX_NUMBER_OF_REGEX_RULES,
      } = browser.declarativeNetRequest;
      browser.test.sendMessage("dnr-namespace-properties", {
        GUARANTEED_MINIMUM_STATIC_RULES,
        MAX_NUMBER_OF_STATIC_RULESETS,
        MAX_NUMBER_OF_ENABLED_STATIC_RULESETS,
        MAX_NUMBER_OF_DISABLED_STATIC_RULES,
        MAX_NUMBER_OF_DYNAMIC_AND_SESSION_RULES,
        MAX_NUMBER_OF_DYNAMIC_RULES,
        MAX_NUMBER_OF_SESSION_RULES,
        MAX_NUMBER_OF_REGEX_RULES,
      });
    }'''))

        extension.startup()

        self.is_(extension.await_message('dnr-namespace-properties'), {
            **EXTENSION_DNR_LIMITS,
            # The following is a deprecated limit and so it is still available to the
            # extensions as an API namespace property but it is not part of the limits
            # exported by ExtensionDNRLimits and actually enforced internally.
            'MAX_NUMBER_OF_DYNAMIC_AND_SESSION_RULES': min(
                EXTENSION_DNR_LIMITS['MAX_NUMBER_OF_DYNAMIC_RULES'],
                EXTENSION_DNR_LIMITS['MAX_NUMBER_OF_SESSION_RULES']),
        }, 'Got the expected limits values set on the dnr namespace')

        extension.unload()
