"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_dnr_update_static_rules.js.

The add-ons' code is Firefox's, as it is (head_dnr_static_rules.py). The add-on
manager's upgrade() is the new version loaded over the old one, and its
restart a restart of the browser.

Firefox's test lowers extensions.dnr.max_number_of_disabled_static_rules to 5.
This browser has no such pref, so the port goes to its limit, which is Firefox's
default too. Left out: the starts with an even lower limit than the rules
disabled before, and every look into Gecko's store of the rules.

Beyond the guaranteed minimum, Chromium shares 300000 more static rules between
all extensions, so the expected counts have them on top. getDisabledRuleIds()
answers with sorted ids.
"""

from extension_test_utils import FirefoxTest
from firefox.head_dnr import get_dnr_rule
from firefox.head_dnr_static_rules import (
    assert_get_available_static_rule_count,
    assert_get_disabled_rule_ids,
    assert_get_enabled_rulesets,
    assert_test_match_outcome,
    call,
    get_dnr_extension,
    restart,
    update_enabled_rulesets,
    update_static_rules,
)

# Firefox's GUARANTEED_MINIMUM_STATIC_RULES and Chromium's shared rules.
AVAILABLE_STATIC_RULES = 30000 + 300000
# Firefox's default, from ExtensionDNRLimits.sys.mjs.
MAX_NUMBER_OF_DISABLED_STATIC_RULES = 5000


def block_domain(rule_id, domain):
    return get_dnr_rule(id=rule_id, condition={
        'resourceTypes': ['xmlhttprequest'], 'requestDomains': [domain]})


class DnrUpdateStaticRulesTest(FirefoxTest):

    def test_01_update_individual_static_rules(self):
        ruleset1 = [block_domain(1, 'example.com')]
        ruleset2 = [block_domain(1, 'example.org'), block_domain(2, 'example2.org')]
        rule_resources = [
            {'id': 'ruleset1', 'enabled': False, 'path': 'ruleset1.json'},
            {'id': 'ruleset2', 'enabled': True, 'path': 'ruleset2.json'},
        ]
        files = {'ruleset1.json': ruleset1, 'ruleset2.json': ruleset2}
        addon_id = 'update-individual-static-rules@xpcshell'

        extension = self.load_extension(**get_dnr_extension(
            rule_resources, files, id=addon_id, use_addon_manager='permanent'))
        extension.startup()
        extension.await_message('bgpage:ready')

        expected_count = AVAILABLE_STATIC_RULES - len(ruleset2)
        assert_get_enabled_rulesets(extension, ['ruleset2'])
        assert_get_available_static_rule_count(extension, expected_count)

        example_org = {'url': 'https://example.org', 'type': 'xmlhttprequest'}
        example_com = {'url': 'https://example.com', 'type': 'xmlhttprequest'}

        # Sanity-check
        assert_test_match_outcome(
            extension, example_org, {'matchedRules': [{'ruleId': 1, 'rulesetId': 'ruleset2'}]},
            'Expect rule from ruleset2 to be matched on the test request')

        # Test errors on invalid ruleset ids
        error = {'rejectedWithErrorMessage': 'Invalid ruleset id: "non-existing-ruleset"'}
        self.is_(call(extension, 'getDisabledRuleIds', {'rulesetId': 'non-existing-ruleset'}),
                 error, 'Got the expected error rejected by getDisableRuleIds')
        self.is_(update_static_rules(extension, {
            'rulesetId': 'non-existing-ruleset', 'disableRuleIds': [1],
        }), [error], 'Got the expected error rejected by updateStaticRules')

        # Test disabling ruleId on enabled static ruleset
        update_static_rules(extension, {
            'rulesetId': 'ruleset2',
            'disableRuleIds': [1, 2, 999],
            'enableRuleIds': [2, 111],
        })
        # Non-existing ruleset id are still added to the disabled rule ids
        # in Chrome and so we also match the same behavior in Firefox too.
        assert_get_disabled_rule_ids(extension, 'ruleset2', [1, 999])

        # Disabled rule shouldn't change the quota.
        assert_get_available_static_rule_count(extension, expected_count)

        assert_test_match_outcome(
            extension, example_org, {'matchedRules': []},
            'Expect disabled rule from ruleset2 to not be matched on the test request')

        # Test enabling and disabling the same ruleId leaves the disabled rules id unchanged
        update_static_rules(extension, {
            'rulesetId': 'ruleset2',
            'disableRuleIds': [999],
            # The number of times a rule id is specified does not matter,
            # the behavior is still the same as if the rule id was specified
            # only once (enabling + disabling the same rule id will still
            # disable it).
            'enableRuleIds': [999, 999, 999],
        })
        assert_get_disabled_rule_ids(extension, 'ruleset2', [1, 999])
        assert_get_available_static_rule_count(extension, expected_count)

        # Test disabling ruleId on disabled static ruleset
        update_static_rules(extension, {'rulesetId': 'ruleset1', 'disableRuleIds': [666, 1]})
        assert_get_disabled_rule_ids(extension, 'ruleset2', [1, 999])
        assert_get_disabled_rule_ids(extension, 'ruleset1', [1, 666])
        assert_get_available_static_rule_count(extension, expected_count)

        # Enable static ruleset1
        expected_count = AVAILABLE_STATIC_RULES - len(ruleset1) - len(ruleset2)

        update_enabled_rulesets(extension, {'enableRulesetIds': ['ruleset1']})
        assert_get_enabled_rulesets(extension, ['ruleset1', 'ruleset2'])
        assert_get_available_static_rule_count(extension, expected_count)

        assert_test_match_outcome(
            extension, example_com, {'matchedRules': []},
            'Expect disabled rule from ruleset1 to not be matched on the test request')

        update_static_rules(extension, {'rulesetId': 'ruleset1', 'enableRuleIds': [1]})
        assert_get_available_static_rule_count(extension, expected_count)

        assert_test_match_outcome(
            extension, example_com, {'matchedRules': [{'ruleId': 1, 'rulesetId': 'ruleset1'}]},
            'Expect re-enabled rule from ruleset1 to be matched on the test request')

        # Test disabled rules after a restart
        restart(self, extension)

        # Test disabled rules has been restored from the stored data
        assert_get_enabled_rulesets(extension, ['ruleset1', 'ruleset2'])
        assert_get_disabled_rule_ids(extension, 'ruleset1', [666])
        assert_get_disabled_rule_ids(extension, 'ruleset2', [1, 999])
        assert_get_available_static_rule_count(extension, expected_count)
        assert_test_match_outcome(
            extension, example_com, {'matchedRules': [{'ruleId': 1, 'rulesetId': 'ruleset1'}]},
            'Expect re-enabled rule from ruleset1 to be matched on the test request')

        # Test disabled rule ids are dropped on addon updates to a new version
        updated = self.load_extension(**get_dnr_extension(
            rule_resources, files, id=addon_id, version='3.0'))
        updated.startup()
        updated.await_message('bgpage:ready')

        assert_get_enabled_rulesets(updated, ['ruleset2'])
        assert_get_disabled_rule_ids(updated, 'ruleset1', [])
        assert_get_disabled_rule_ids(updated, 'ruleset2', [])

        extension.unload()
        updated.unload()

    def test_02_max_disabled_static_rules_limit(self):
        rules = [block_domain(i + 1, 'example.com')
                 for i in range(MAX_NUMBER_OF_DISABLED_STATIC_RULES + 1)]
        too_many = [rule['id'] for rule in rules]

        extension = self.load_extension(**get_dnr_extension([
            {'id': 'ruleset1', 'enabled': False, 'path': 'ruleset1.json'},
            {'id': 'ruleset2', 'enabled': True, 'path': 'ruleset2.json'},
        ], {'ruleset1.json': rules, 'ruleset2.json': rules},
            id='max-disabled-static-rules-limit@xpcshell'))
        extension.startup()
        extension.await_message('bgpage:ready')

        # Sanity check.
        assert_get_enabled_rulesets(extension, ['ruleset2'])
        assert_get_disabled_rule_ids(extension, 'ruleset1', [])
        assert_get_disabled_rule_ids(extension, 'ruleset2', [])

        # Disable a number of rules below the limit.
        update_static_rules(extension, {'rulesetId': 'ruleset1', 'disableRuleIds': [1]})
        assert_get_disabled_rule_ids(extension, 'ruleset1', [1])

        update_static_rules(extension, {'rulesetId': 'ruleset2', 'disableRuleIds': [2]})
        assert_get_disabled_rule_ids(extension, 'ruleset2', [2])

        # Verify limit applied on both enabled and disabled rules.
        error = {'rejectedWithErrorMessage': 'Number of individually disabled static rules exceeds '
                                             'MAX_NUMBER_OF_DISABLED_STATIC_RULES limit'}
        self.is_(update_static_rules(extension, {'rulesetId': 'ruleset1', 'disableRuleIds': too_many}),
                 [error], 'Got the expected error rejected by updateStaticRules exceeding limit on '
                 'disabled ruleset')
        self.is_(update_static_rules(extension, {'rulesetId': 'ruleset2', 'disableRuleIds': too_many}),
                 [error], 'Got the expected error rejected by updateStaticRules exceeding limit on '
                 'enabled ruleset')

        # Expect the disabled rules to stay unchanged.
        assert_get_disabled_rule_ids(extension, 'ruleset1', [1])
        assert_get_disabled_rule_ids(extension, 'ruleset2', [2])

        extension.unload()
