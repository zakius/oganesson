"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_dnr_dynamic_rules.js.

The add-ons' code is Firefox's, as it is, but for testInvalidRule(): the
test's messages are JSON here, so an error's RegExp comes as its source. The
add-on manager's upgrade() is another version loaded over the add-on, and its
restart a restart of the browser.

Gecko's getDynamicRules() gives a rule with null for each key that the add-on
left out (getSchemaNormalizedRules()); Chromium's has no such key. The port
expects the rule as the add-on gave it.

An add-on may have 30000 dynamic rules here, Chromium's limit, and 5000 session
rules. Firefox allows 5000 of both, so its dynamic_rules_count_limits adds the
same rules to both rulesets; the port gives the session only the first 5000.

Left out: every look into Gecko's store of the rules (assertDNRStoreData(),
its files, its startup cache and how often it was read) and its rule manager,
and the tasks or checks that are only about these or about Gecko's telemetry:
stored_dynamic_rules_exceeding_limits, the corrupted stores of
save_and_load_dynamic_rules and dynamic_rules_telemetry.
"""

from extension_test_utils import FirefoxTest
from firefox.head_dnr import get_dnr_rule

# This function is serialized and called in the context of the test extension's
# background page. dnrTestUtils is passed to the background function.
MAKE_DNR_TEST_UTILS = '''function makeDnrTestUtils() {
  const dnrTestUtils = {};
  const dnr = browser.declarativeNetRequest;

  function serializeForLog(data) {
    // JSON-stringify, but drop null values (replacing them with undefined
    // causes JSON.stringify to drop them), so that optional keys with the null
    // values are hidden.
    let str = JSON.stringify(data, rep => rep ?? undefined);
    return str;
  }

  async function testInvalidRule(
    rule,
    expectedError,
    isSchemaError,
    isErrorRegExp
  ) {
    if (isErrorRegExp) {
      expectedError = new RegExp(expectedError);
    }
    if (isSchemaError) {
      // Schema validation error = thrown error instead of a rejection.
      browser.test.assertThrows(
        () => dnr.updateDynamicRules({ addRules: [rule] }),
        expectedError,
        `Rule should be invalid (schema-validated): ${serializeForLog(rule)}`
      );
    } else {
      await browser.test.assertRejects(
        dnr.updateDynamicRules({ addRules: [rule] }),
        expectedError,
        `Rule should be invalid: ${serializeForLog(rule)}`
      );
    }
  }

  Object.assign(dnrTestUtils, {
    testInvalidRule,
    serializeForLog,
  });
  return dnrTestUtils;
}'''


class DnrDynamicRulesTest(FirefoxTest):

    def load_dnr_extension(self, background, id='test-dynamic-rules@test-extension',
                           use_addon_manager=None, files=None, **manifest):
        extension = self.load_extension(
            background=f'({background})(({MAKE_DNR_TEST_UTILS})())',
            use_addon_manager=use_addon_manager,
            files=files,
            manifest={
                'manifest_version': 3,
                'permissions': ['declarativeNetRequest', 'declarativeNetRequestFeedback'],
                'browser_specific_settings': {'gecko': {'id': id}},
                **manifest,
            })
        extension.startup()
        return extension

    def run_as_dnr_extension(self, background):
        extension = self.load_dnr_extension(background)
        extension.await_finish()
        extension.unload()

    def call_test_message_handler(self, extension, test_message, *args):
        extension.send_message(test_message, *args)
        return extension.await_message(f'{test_message}:done')

    def test_01_dynamic_rule_registration(self):
        self.run_as_dnr_extension('''async () => {
      const dnr = browser.declarativeNetRequest;

      await dnr.updateDynamicRules({
        addRules: [{ id: 1, condition: {}, action: { type: "block" } }],
      });

      const url = "https://example.com/some-dummy-url";
      const type = "font";
      browser.test.assertDeepEq(
        { matchedRules: [{ ruleId: 1, rulesetId: "_dynamic" }] },
        await dnr.testMatchOutcome({ url, type }),
        "Dynamic rule matched after registration"
      );

      await dnr.updateDynamicRules({
        removeRuleIds: [
          1,
          1234567890, // Invalid rules should be ignored.
        ],
        addRules: [{ id: 2, condition: {}, action: { type: "block" } }],
      });
      browser.test.assertDeepEq(
        { matchedRules: [{ ruleId: 2, rulesetId: "_dynamic" }] },
        await dnr.testMatchOutcome({ url, type }),
        "Dynamic rule matched after update"
      );

      await dnr.updateDynamicRules({ removeRuleIds: [2] });
      browser.test.assertDeepEq(
        { matchedRules: [] },
        await dnr.testMatchOutcome({ url, type }),
        "Dynamic rule not matched after unregistration"
      );

      browser.test.notifyPass();
    }''')

    def test_02_dynamic_rules_count_limits(self):
        self.run_as_dnr_extension('''async () => {
      const dnr = browser.declarativeNetRequest;
      const [dyamicRules, sessionRules] = await Promise.all([
        dnr.getDynamicRules(),
        dnr.getSessionRules(),
      ]);

      browser.test.assertDeepEq(
        { session: [], dynamic: [] },
        { session: sessionRules, dynamic: dyamicRules },
        "Expect no session and no dynamic rules"
      );

      const { MAX_NUMBER_OF_DYNAMIC_RULES, MAX_NUMBER_OF_SESSION_RULES } = dnr;
      const DUMMY_RULE = {
        action: { type: "block" },
        condition: { resourceTypes: ["main_frame"] },
      };
      const rules = [];
      for (let i = 0; i < MAX_NUMBER_OF_DYNAMIC_RULES; i++) {
        rules.push({ ...DUMMY_RULE, id: i + 1 });
      }

      await browser.test.assertRejects(
        dnr.updateDynamicRules({
          addRules: [
            ...rules,
            { ...DUMMY_RULE, id: MAX_NUMBER_OF_DYNAMIC_RULES + 1 },
          ],
        }),
        `Number of rules in ruleset "_dynamic" exceeds MAX_NUMBER_OF_DYNAMIC_RULES.`,
        "Got the expected rejection of exceeding the number of dynamic rules allowed"
      );

      await dnr.updateDynamicRules({
        addRules: rules,
      });
      browser.test.assertEq(
        MAX_NUMBER_OF_DYNAMIC_RULES,
        (await dnr.getDynamicRules()).length,
        "Got the expected number of dynamic rules stored"
      );

      await dnr.updateDynamicRules({
        removeRuleIds: rules.map(r => r.id),
      });

      browser.test.assertEq(
        0,
        (await dnr.getDynamicRules()).length,
        "All dynamic rules should have been removed"
      );

      browser.test.log(
        "Verify rules count limits with multiple async API calls"
      );

      const [updateDynamicRulesSingle, updateDynamicRulesTooMany] =
        await Promise.allSettled([
          dnr.updateDynamicRules({
            addRules: [
              {
                ...DUMMY_RULE,
                id: MAX_NUMBER_OF_DYNAMIC_RULES + 1,
              },
            ],
          }),
          dnr.updateDynamicRules({ addRules: rules }),
        ]);

      browser.test.assertDeepEq(
        updateDynamicRulesSingle,
        { status: "fulfilled", value: undefined },
        "Expect the first updateDynamicRules call to be successful"
      );

      await browser.test.assertRejects(
        updateDynamicRulesTooMany?.status === "rejected"
          ? Promise.reject(updateDynamicRulesTooMany.reason)
          : Promise.resolve(),
        `Number of rules in ruleset "_dynamic" exceeds MAX_NUMBER_OF_DYNAMIC_RULES.`,
        "Got the expected rejection on the second call exceeding the number of dynamic rules allowed"
      );

      browser.test.assertDeepEq(
        (await dnr.getDynamicRules()).map(rule => rule.id),
        [MAX_NUMBER_OF_DYNAMIC_RULES + 1],
        "Got the expected dynamic rules"
      );

      await dnr.updateDynamicRules({
        removeRuleIds: [MAX_NUMBER_OF_DYNAMIC_RULES + 1],
      });

      const [updateSessionResult, updateDynamicResult] =
        await Promise.allSettled([
          dnr.updateSessionRules({
            addRules: rules.slice(0, MAX_NUMBER_OF_SESSION_RULES),
          }),
          dnr.updateDynamicRules({ addRules: rules }),
        ]);

      browser.test.assertDeepEq(
        updateDynamicResult,
        { status: "fulfilled", value: undefined },
        "Expect the number of dynamic rules to be still allowed, despite the session rule added"
      );

      // NOTE: In this test we do not exceed the quota of session rules. The
      // updateSessionRules call here is to verify that the quota of session and
      // dynamic rules are separate. The limits for session rules are tested
      // by session_rules_total_rule_limit in test_ext_dnr_session_rules.js.
      browser.test.assertDeepEq(
        updateSessionResult,
        { status: "fulfilled", value: undefined },
        "Got expected success from the updateSessionRules request"
      );

      browser.test.assertDeepEq(
        {
          sessionRulesCount: MAX_NUMBER_OF_SESSION_RULES,
          dynamicRulesCount: MAX_NUMBER_OF_DYNAMIC_RULES,
        },
        {
          sessionRulesCount: (await dnr.getSessionRules()).length,
          dynamicRulesCount: (await dnr.getDynamicRules()).length,
        },
        "Got expected session and dynamic rules counts"
      );

      browser.test.notifyPass();
    }''')

    def test_03_save_and_load_dynamic_rules(self):
        background = '''async dnrTestUtils => {
      const dnr = browser.declarativeNetRequest;

      browser.test.onMessage.addListener(async (msg, ...args) => {
        switch (msg) {
          case "assertGetDynamicRules": {
            const [{ expectedRules, filter }] = args;
            browser.test.assertDeepEq(
              expectedRules,
              await dnr.getDynamicRules(filter),
              "getDynamicRules() resolves to the expected dynamic rules"
            );
            break;
          }
          case "testUpdateDynamicRules": {
            const [{ updateRulesRequests, expectedRules }] = args;
            const promiseResults = await Promise.allSettled(
              updateRulesRequests.map(updateRuleOptions =>
                dnr.updateDynamicRules(updateRuleOptions)
              )
            );

            // All calls should have been resolved successfully.
            for (const [i, request] of updateRulesRequests.entries()) {
              browser.test.assertDeepEq(
                { status: "fulfilled", value: undefined },
                promiseResults[i],
                `Expect resolved updateDynamicRules request for ${dnrTestUtils.serializeForLog(
                  request
                )}`
              );
            }

            browser.test.assertDeepEq(
              expectedRules,
              await dnr.getDynamicRules(),
              "getDynamicRules resolves to the expected updated dynamic rules"
            );
            break;
          }
          case "testInvalidDynamicAddRule": {
            const [{ rule, expectedError, isSchemaError, isErrorRegExp }] =
              args;
            await dnrTestUtils.testInvalidRule(
              rule,
              expectedError,
              isSchemaError,
              isErrorRegExp
            );
            break;
          }
          default:
            browser.test.fail(
              `Got unexpected unhandled test message: "${msg}"`
            );
            break;
        }

        browser.test.sendMessage(`${msg}:done`);
      });

      browser.test.sendMessage("bgpage:ready");
    }'''
        extension = self.load_dnr_extension(background, use_addon_manager='permanent')
        extension.await_message('bgpage:ready')

        def assert_get_dynamic_rules(expected_rules, **options):
            self.call_test_message_handler(
                extension, 'assertGetDynamicRules', {'expectedRules': expected_rules, **options})

        assert_get_dynamic_rules([])

        rules = [
            get_dnr_rule(id=1, action={'type': 'allow'}, condition={'resourceTypes': ['main_frame']}),
            get_dnr_rule(id=2, condition={'resourceTypes': ['main_frame', 'script']}),
        ]

        # Verify updateDynamicRules adding new valid rules
        # Send two concurrent API requests, the first one adds 3 rules and the second
        # one removing a rule defined in the first call, the result of the combined
        # API calls is expected to only store 2 dynamic rules in the DNR store.
        self.call_test_message_handler(extension, 'testUpdateDynamicRules', {
            'updateRulesRequests': [
                {'addRules': [*rules, get_dnr_rule(id=3)]},
                {'removeRuleIds': [3]},
            ],
            'expectedRules': rules,
        })

        # Verify getDynamicRules with some filters
        # An empty list of rule IDs should return no rule.
        assert_get_dynamic_rules([], filter={'ruleIds': []})
        # Non-existent rule ID.
        assert_get_dynamic_rules([], filter={'ruleIds': [456]})
        assert_get_dynamic_rules([rules[0]], filter={'ruleIds': [1]})
        assert_get_dynamic_rules([rules[1]], filter={'ruleIds': [2]})
        assert_get_dynamic_rules(rules, filter={'ruleIds': [1, 2]})
        # When `ruleIds` isn't defined, we return all the rules.
        assert_get_dynamic_rules(rules, filter={})

        # Verify updateDynamicRules rejects on new invalid rules
        self.call_test_message_handler(extension, 'testInvalidDynamicAddRule', {
            'rule': rules[0],
            'expectedError': 'Duplicate rule ID: 1',
            'isSchemaError': False,
        })
        self.call_test_message_handler(extension, 'testInvalidDynamicAddRule', {
            'rule': get_dnr_rule(action={'type': 'invalid-action'}),
            'expectedError': 'addRules.0.action.type: Invalid enumeration value "invalid-action"',
            'isSchemaError': True,
            'isErrorRegExp': True,
        })

        # Expect dynamic rules to not have been changed
        assert_get_dynamic_rules(rules)

        # Verify dynamic rules loaded back from disk on addon restart
        extension.set_enabled(False)
        extension.set_enabled(True)
        extension.await_message('bgpage:ready')
        assert_get_dynamic_rules(rules)

        # Verify dynamic rules loaded back as expected on a restart
        self.restart_from_profile()
        extension.wakeup_background()
        extension.await_message('bgpage:ready')
        assert_get_dynamic_rules(rules)

        # Verify updateDynamicRules adding new valid rules and remove one of the existing
        # Expect the first rule to be removed and a new one being added.
        new_rule3 = get_dnr_rule(
            id=3, action={'type': 'allow'}, condition={'resourceTypes': ['main_frame']})
        updated_rules = [rules[1], new_rule3]
        self.call_test_message_handler(extension, 'testUpdateDynamicRules', {
            'updateRulesRequests': [{'addRules': [new_rule3], 'removeRuleIds': [1]}],
            'expectedRules': updated_rules,
        })

        # Verify dynamic rules preserved across addon updates
        extension = self.load_dnr_extension(
            background, version='2.0',
            declarative_net_request={'rule_resources': [
                {'id': 'ruleset_1', 'enabled': True, 'path': 'ruleset_1.json'}]},
            files={'ruleset_1.json': [
                get_dnr_rule(id=4, condition={'resourceTypes': ['xmlhttprequest']})]})
        extension.await_message('bgpage:ready')
        assert_get_dynamic_rules(updated_rules)

        # Verify rules after extension downgrade
        extension = self.load_dnr_extension(background, version='1.0')
        extension.await_message('bgpage:ready')
        assert_get_dynamic_rules(updated_rules)

        # Verify rules after extension upgrade to one without DNR permissions
        extension = self.load_dnr_extension('''async () => {
      browser.test.assertEq(
        browser.declarativeNetRequest,
        undefined,
        "Expect DNR API namespace to not be available"
      );
      browser.test.sendMessage("bgpage:ready");
    }''', version='1.1', permissions=[])
        extension.await_message('bgpage:ready')

        # Verify rules are loaded back after upgrading again to one with DNR permissions
        extension = self.load_dnr_extension(background, version='1.2')
        extension.await_message('bgpage:ready')
        extension.set_enabled(False)
        extension.set_enabled(True)
        extension.await_message('bgpage:ready')
        assert_get_dynamic_rules(updated_rules)

        extension.unload()

    def test_04_tabId_conditions_invalid_in_dynamic_rules(self):
        self.run_as_dnr_extension('''async dnrTestUtils => {
      await dnrTestUtils.testInvalidRule(
        { id: 1, action: { type: "block" }, condition: { tabIds: [1] } },
        "tabIds and excludedTabIds can only be specified in session rules"
      );
      await dnrTestUtils.testInvalidRule(
        {
          id: 1,
          action: { type: "block" },
          condition: { excludedTabIds: [1] },
        },
        "tabIds and excludedTabIds can only be specified in session rules"
      );
      browser.test.assertDeepEq(
        [],
        await browser.declarativeNetRequest.getDynamicRules(),
        "Expect the invalid rules to not be enabled"
      );
      browser.test.notifyPass();
    }''')

    # Regression test for https://bugzilla.mozilla.org/show_bug.cgi?id=1921353:
    # after a restart, the rules of an add-on that had none before could not be
    # registered or updated, and those it registered then were gone after the
    # next restart.
    #
    # See also test_ext_dnr_static_rules.py for the similar test with static rules.
    def test_05_register_dynamic_rules_after_restart(self):
        extension = self.load_dnr_extension(
            '''() => {
      const dnr = browser.declarativeNetRequest;

      browser.runtime.onInstalled.addListener(async () => {
        browser.test.assertDeepEq(
          await dnr.getDynamicRules(),
          [],
          "No DNR rules at install time"
        );
        browser.test.sendMessage("onInstalled");
      });
      browser.test.onMessage.addListener(async msg => {
        if (msg === "get_rule_count") {
          browser.test.sendMessage(
            "get_rule_count:done",
            (await dnr.getDynamicRules()).length
          );
          return;
        } else if (msg === "zero_to_one_rule") {
          await dnr.updateDynamicRules({
            addRules: [{ id: 1, condition: {}, action: { type: "block" } }],
          });
        } else if (msg === "one_to_zero_rules") {
          await dnr.updateDynamicRules({ removeRuleIds: [1] });
        } else {
          browser.test.fail(`Unexpected message: ${msg}`);
        }
        browser.test.sendMessage(`${msg}:done`);
      });
      browser.runtime.onStartup.addListener(async () => {
        browser.test.sendMessage("onStartup");
      });
    }''',
            id='test-dnr-restart-and-rule-registration-changes@test-extension',
            use_addon_manager='permanent')
        extension.await_message('onInstalled')
        self.restart_from_profile()
        extension.await_message('onStartup')

        # Regression test 1: before bug 1921353 was fixed, the test got stuck here
        # because the getDynamicRules() call after a restart unexpectedly failed
        # with "this._data.get(...) is undefined".
        self.is_(self.call_test_message_handler(extension, 'get_rule_count'), 0,
                 'Started and without rules')

        self.call_test_message_handler(extension, 'zero_to_one_rule')
        self.restart_from_profile()
        extension.await_message('onStartup')

        # Regression test 2: before bug 1921353 was fixed, even with a fix to the
        # previous bug, the dynamic rules would not be read at startup.
        self.is_(self.call_test_message_handler(extension, 'get_rule_count'), 1,
                 'Started and should see the previously registered dynamic rule')

        # For full coverage, also verify the start when there are really 0 rules.
        self.call_test_message_handler(extension, 'one_to_zero_rules')
        self.restart_from_profile()
        extension.await_message('onStartup')
        self.is_(self.call_test_message_handler(extension, 'get_rule_count'), 0,
                 'Started without rules, should not see rules')

        # Regression test for bug 2006233: an extension without enabled rules
        # should not prevent the read for extension2 (with rules).
        extension2 = self.load_dnr_extension(
            '''() => {
      const dnr = browser.declarativeNetRequest;

      browser.runtime.onInstalled.addListener(async () => {
        await dnr.updateDynamicRules({
          addRules: [{ id: 1, condition: {}, action: { type: "block" } }],
        });
        browser.test.sendMessage("dynamic_rules_registered_on_install");
      });
      browser.runtime.onStartup.addListener(async () => {
        browser.test.assertEq(
          1,
          (await dnr.getDynamicRules()).length,
          "Rule still registered after restart"
        );
        browser.test.sendMessage("dynamic_rules_still_registered");
      });
    }''',
            id='test-dnr-restart-with-rules-after-one-without@test-extension',
            use_addon_manager='permanent')
        extension2.await_message('dynamic_rules_registered_on_install')

        self.restart_from_profile()
        extension2.await_message('dynamic_rules_still_registered')

        # The browser restarted for extension2 too, and installed the first add-on again: how
        # often its listeners ran is not the test's.
        extension.flush()
        extension.messages.clear()
        extension.unload()
        extension2.unload()
