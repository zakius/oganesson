"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_dnr_regexFilter_limits.js.

The add-ons' code is Firefox's, as it is. The test disables and enables its
installed add-on between the steps, as set_enabled() does.

Left out: the steps with another quota (Firefox's pref
extensions.dnr.max_number_of_regex_rules, which this browser doesn't have):
testPart3 and testPart4 of session_and_dynamic_regexFilter_limit, and testPart5
and testPart6 of static_regexFilter_limit; and Gecko's console messages about a
ruleset that it ignores.
"""

from extension_test_utils import FirefoxTest

MAX_NUMBER_OF_REGEX_RULES = 1000

# This file verifies the quota on regexFilter rules for all ruleset.
#
# The generic rule limits (not specific to regexFilter) are covered elsewhere:
# - session_rules_total_rule_limit in test_ext_dnr_session_rules.py
# - dynamic_rules_count_limits in test_ext_dnr_dynamic_rules.py
#   (also checks that the quota of session and dynamic rules are separate.)

BACKGROUND = '''function background(testCases) {
    browser.test.onMessage.addListener(async testName => {
      try {
        browser.test.log(`Starting backgroundFn for ${testName}`);
        await testCases.find(({ name }) => name === testName).backgroundFn();
      } catch (e) {
        browser.test.fail(`Unexpected error for ${testName}: ${e}`);
      }
      browser.test.log(`Completed backgroundFn for ${testName}`);
      browser.test.sendMessage(`${testName}:done`);
    });
    browser.test.sendMessage("background_started");
  }'''


def gen_static_rules(count):
    return [{'id': i, 'condition': {'regexFilter': f'prefix_{i}_suffix'}, 'action': {'type': 'block'}}
            for i in range(1, count + 1)]


class DnrRegexFilterLimitsTest(FirefoxTest):

    def start_or_reload_extension_for_each(self, test_cases, files=None, **manifest):
        """Starts an extension composed of the given test cases, {name: function
        that runs in its background}, and reloads it before each further one."""
        cases = ','.join(f'{{name:"{name}",backgroundFn:{function}}}'
                         for name, function in test_cases.items())
        extension = self.load_extension(
            background=f'({BACKGROUND})([{cases}])',
            manifest={
                'manifest_version': 3,
                'permissions': ['declarativeNetRequest', 'declarativeNetRequestFeedback'],
                'browser_specific_settings': {'gecko': {'id': 'dnr@ext'}},
                **manifest,
            },
            files=files)
        for i, name in enumerate(test_cases):
            if i == 0:
                extension.startup()
            else:
                extension.set_enabled(False)
                extension.set_enabled(True)
            extension.await_message('background_started')
            extension.send_message(name)
            extension.await_message(f'{name}:done')
        extension.unload()

    def test_01_session_and_dynamic_regexFilter_limit(self):
        self.start_or_reload_extension_for_each({
            'testPart1_session_and_dynamic_quota': '''async function testPart1_session_and_dynamic_quota() {
    let rules = [];
    const { MAX_NUMBER_OF_REGEX_RULES } = browser.declarativeNetRequest;
    for (let i = 1; i <= MAX_NUMBER_OF_REGEX_RULES; ++i) {
      rules.push({
        id: i,
        condition: { regexFilter: `prefix_${i}_suffix` },
        action: { type: "block" },
      });
    }
    const lastRuleId = rules[rules.length - 1].id;

    browser.test.log(`Adding ${rules.length} regex rules (dynamic)`);
    await browser.declarativeNetRequest.updateDynamicRules({
      addRules: rules,
    });

    browser.test.assertDeepEq(
      { matchedRules: [{ ruleId: lastRuleId, rulesetId: "_dynamic" }] },
      await browser.declarativeNetRequest.testMatchOutcome({
        url: `http://example.com/prefix_${lastRuleId}_suffix`,
        type: "other",
      }),
      "Expected last regexFilter to match the request"
    );

    // Dynamic and session rules should have a separate quota for regexFilter.
    browser.test.log(`Adding ${rules.length} regex rules (session)`);
    await browser.declarativeNetRequest.updateSessionRules({
      addRules: rules,
    });

    browser.test.assertDeepEq(
      { matchedRules: [{ ruleId: lastRuleId, rulesetId: "_session" }] },
      await browser.declarativeNetRequest.testMatchOutcome({
        url: `http://example.com/prefix_${lastRuleId}_suffix`,
        type: "other",
      }),
      "Expected registered regexFilter to match"
    );

    // Now we should not be able to add another one.
    const newRule = {
      id: lastRuleId + 1,
      condition: { regexFilter: "." },
      action: { type: "block" },
    };
    await browser.test.assertRejects(
      browser.declarativeNetRequest.updateSessionRules({ addRules: [newRule] }),
      `Number of regexFilter rules in ruleset "_session" exceeds MAX_NUMBER_OF_REGEX_RULES.`,
      "Should not allow regexFilter over quota for session ruleset"
    );
    await browser.test.assertRejects(
      browser.declarativeNetRequest.updateDynamicRules({ addRules: [newRule] }),
      `Number of regexFilter rules in ruleset "_dynamic" exceeds MAX_NUMBER_OF_REGEX_RULES.`,
      "Should not allow regexFilter over quota for dynamic ruleset"
    );
  }''',
            'testPart2_after_reload': '''async function testPart2_after_reload() {
    browser.test.assertEq(
      0,
      (await browser.declarativeNetRequest.getSessionRules()).length,
      "Session rules gone after restart"
    );
    let rules = await browser.declarativeNetRequest.getDynamicRules();
    browser.test.assertEq(
      browser.declarativeNetRequest.MAX_NUMBER_OF_REGEX_RULES,
      rules.length,
      "Dynamic regexFilter rules still there after restart"
    );

    // This confirms that the quota for session rules is not somehow persisted
    // somewhere else.
    browser.test.log(`Verifying that we can add ${rules.length} rules again.`);
    await browser.declarativeNetRequest.updateSessionRules({
      addRules: rules,
    });
  }''',
        })

    def test_02_static_regexFilter_limit(self):
        self.start_or_reload_extension_for_each({
            'testPart1_start_over_static_quota': '''async function testPart1_start_over_static_quota() {
    browser.test.assertDeepEq(
      ["just_one", "just_two"],
      await browser.declarativeNetRequest.getEnabledRulesets(),
      "Should only load rules that fit in the quota for static rules"
    );
  }''',
            # The extension has not called updateEnabledRulesets, so the "enabled"
            # state of limit_minus_2 from manifest.json is still the extension's
            # desired state for the ruleset.
            'testPart2_after_reload': '''async function testPart2_after_reload() {
    // Should still be the same.
    browser.test.assertDeepEq(
      ["just_one", "just_two"],
      await browser.declarativeNetRequest.getEnabledRulesets(),
      "Should only load rules that fit in the quota for static rules (again)"
    );

    await browser.declarativeNetRequest.updateEnabledRulesets({
      disableRulesetIds: ["just_one"],
    });

    browser.test.assertDeepEq(
      ["just_two"],
      await browser.declarativeNetRequest.getEnabledRulesets(),
      "After disabling 'just_one', there should only be one enabled ruleset"
    );
  }''',
            'testPart3_after_updateEnabledRulesets_within_limit': '''async function testPart3_after_updateEnabledRulesets_within_limit() {
    browser.test.assertDeepEq(
      ["just_two"],
      await browser.declarativeNetRequest.getEnabledRulesets(),
      "limit_minus_2 should still be disabled because of a previous updateEnabledRulesets call"
    );

    // This should succeed, as there is now enough space.
    await browser.declarativeNetRequest.updateEnabledRulesets({
      enableRulesetIds: ["limit_minus_2"],
    });
    browser.test.assertDeepEq(
      ["just_two", "limit_minus_2"],
      await browser.declarativeNetRequest.getEnabledRulesets(),
      "limit_minus_2 should be enabled by updateEnabledRulesets"
    );

    await browser.test.assertRejects(
      browser.declarativeNetRequest.updateEnabledRulesets({
        enableRulesetIds: ["just_one"],
      }),
      `Number of regexFilter rules across all enabled static rulesets exceeds MAX_NUMBER_OF_REGEX_RULES if ruleset "just_one" were to be enabled.`,
      "Should not be able to enable just_one because limit was reached"
    );
  }''',
            'testPart4_toggling_rulesets_at_quota': '''async function testPart4_toggling_rulesets_at_quota() {
    browser.test.assertDeepEq(
      ["just_two", "limit_minus_2"],
      await browser.declarativeNetRequest.getEnabledRulesets(),
      "Should have the two rulesets occupying all quota from the previous run"
    );

    await browser.declarativeNetRequest.updateEnabledRulesets({
      disableRulesetIds: ["just_two"],
      enableRulesetIds: ["just_one"],
    });
    browser.test.assertDeepEq(
      ["just_one", "limit_minus_2"],
      await browser.declarativeNetRequest.getEnabledRulesets(),
      "Should be able to replace a ruleset as long as the result is within quota"
    );

    // Try to enable just_one + just_two (+existing limit_minus_2).
    await browser.test.assertRejects(
      browser.declarativeNetRequest.updateEnabledRulesets({
        disableRulesetIds: ["just_one"],
        enableRulesetIds: ["just_one", "just_two"],
      }),
      `Number of regexFilter rules across all enabled static rulesets exceeds MAX_NUMBER_OF_REGEX_RULES if ruleset "just_two" were to be enabled.`,
      "Should reject updateEnabledRulesets that would exceed the quota by 1"
    );
    browser.test.assertDeepEq(
      ["just_one", "limit_minus_2"],
      await browser.declarativeNetRequest.getEnabledRulesets(),
      "Rulesets should not have changed due to rejection"
    );
  }''',
        }, declarative_net_request={'rule_resources': [
            # limit_plus_1 is over quota, but the other rules should be loaded
            # if possible.
            {'id': 'limit_plus_1', 'path': 'limit_plus_1.json', 'enabled': True},
            {'id': 'just_one', 'path': 'just_one.json', 'enabled': True},
            {'id': 'just_two', 'path': 'just_two.json', 'enabled': True},
            {'id': 'limit_minus_2', 'path': 'limit_minus_2.json', 'enabled': True},
            {'id': 'limit_minus_1', 'path': 'limit_minus_1.json', 'enabled': False},
        ]}, files={
            'limit_plus_1.json': gen_static_rules(MAX_NUMBER_OF_REGEX_RULES + 1),
            'just_one.json': gen_static_rules(1),
            'just_two.json': gen_static_rules(2),
            'limit_minus_2.json': gen_static_rules(MAX_NUMBER_OF_REGEX_RULES - 2),
            'limit_minus_1.json': gen_static_rules(MAX_NUMBER_OF_REGEX_RULES - 1),
        })
