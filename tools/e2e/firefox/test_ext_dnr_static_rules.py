"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_dnr_static_rules.js.

The add-ons' code is Firefox's, as it is (head_dnr_static_rules.py). The add-on
manager's upgrade() is the new version loaded over the old one, and its
restart a restart of the browser.

Left out: every look into Gecko's store of the rules (assertDNRStoreData(), its
files, its startup cache and how often it was read), and the tasks or checks
that are only about these or about Gecko's console and telemetry:
load_from_corrupted_data, ruleset_validation, the messages of
tabId_conditions_invalid_in_static_rules and static_rules_telemetry.
load_static_rules leaves out its ruleset_3, whose file is missing on purpose:
Chromium loads no unpacked add-on that names a missing file.
"""

from extension_test_utils import FirefoxTest
from firefox.head_dnr import get_dnr_rule
from firefox.head_dnr_static_rules import (
    assert_get_enabled_rulesets,
    assert_test_match_outcome,
    get_dnr_extension,
    restart,
    update_enabled_rulesets,
    update_static_rules,
)

RULESET1_DATA = [get_dnr_rule(action={'type': 'allow'}, condition={'resourceTypes': ['main_frame']})]
RULESET2_DATA = [get_dnr_rule(condition={'resourceTypes': ['main_frame', 'script']})]


class DnrStaticRulesTest(FirefoxTest):

    def test_01_load_static_rules(self):
        files = {
            'ruleset_1.json': [{
                **RULESET1_DATA[0],
                # Unrecognized props should be allowed.
                'condition': {**RULESET1_DATA[0]['condition'], 'nested_unexpected_prop': True},
                'unexpected_prop': True,
            }],
            'ruleset_2.json': RULESET2_DATA,
        }

        extension = self.load_extension(**get_dnr_extension([
            {'id': 'ruleset_1', 'enabled': True, 'path': 'ruleset_1.json'},
            {'id': 'ruleset_2', 'enabled': True, 'path': 'ruleset_2.json'},
        ], files))
        extension.startup()
        extension.await_message('bgpage:ready')

        assert_get_enabled_rulesets(extension, ['ruleset_1', 'ruleset_2'])

        # Verify matched rules using testMatchOutcome
        test_request_main_frame = {'url': 'https://example.com/some-dummy-url', 'type': 'main_frame'}
        test_request_script = {'url': 'https://example.com/some-dummy-url.js', 'type': 'script'}

        assert_test_match_outcome(
            extension, test_request_main_frame,
            {'matchedRules': [{'ruleId': 1, 'rulesetId': 'ruleset_1'}]},
            'Expect ruleset_1 to be matched on the main-frame test request')
        assert_test_match_outcome(
            extension, test_request_script,
            {'matchedRules': [{'ruleId': 1, 'rulesetId': 'ruleset_2'}]},
            'Expect ruleset_2 to be matched on the script test request')

        # Verify the rules are loaded back
        extension.set_enabled(False)
        extension.set_enabled(True)
        extension.await_message('bgpage:ready')
        assert_get_enabled_rulesets(extension, ['ruleset_1', 'ruleset_2'])

        # Verify matched rules using testMatchOutcome
        assert_test_match_outcome(
            extension, test_request_main_frame,
            {'matchedRules': [{'ruleId': 1, 'rulesetId': 'ruleset_1'}]},
            'Expect ruleset_1 to be matched on the main-frame test request')

        # Verify enabled static rules updated on addon updates
        files = {'ruleset_1.json': RULESET1_DATA, 'ruleset_2.json': RULESET2_DATA}
        extension = self.load_extension(**get_dnr_extension([
            {'id': 'ruleset_1', 'enabled': False, 'path': 'ruleset_1.json'},
            {'id': 'ruleset_2', 'enabled': True, 'path': 'ruleset_2.json'},
        ], files, version='2.0'))
        extension.startup()
        extension.await_message('bgpage:ready')
        assert_get_enabled_rulesets(extension, ['ruleset_2'])

        # Verify matched rules using testMatchOutcome
        assert_test_match_outcome(
            extension, test_request_main_frame,
            {'matchedRules': [{'ruleId': 1, 'rulesetId': 'ruleset_2'}]},
            'Expect ruleset_2 to be matched on the main-frame test request')

        # Verify enabled static rules updated on addon updates even if version in the manifest did
        # not change
        extension = self.load_extension(**get_dnr_extension([
            {'id': 'ruleset_1', 'enabled': True, 'path': 'ruleset_1.json'},
            {'id': 'ruleset_2', 'enabled': False, 'path': 'ruleset_2.json'},
        ], files))
        extension.startup()
        extension.await_message('bgpage:ready')
        assert_get_enabled_rulesets(extension, ['ruleset_1'])

        # Verify matched rules using testMatchOutcome
        assert_test_match_outcome(
            extension, test_request_main_frame,
            {'matchedRules': [{'ruleId': 1, 'rulesetId': 'ruleset_1'}]},
            'Expect ruleset_2 to be matched on the main-script test request')

        # Verify updated addon version with no static rules but declarativeNetRequest permission
        # granted
        extension = self.load_extension(**get_dnr_extension(version='3.0'))
        extension.startup()
        extension.await_message('bgpage:ready')
        assert_get_enabled_rulesets(extension, [])

        # Verify matched rules using testMatchOutcome
        assert_test_match_outcome(
            extension, test_request_script, {'matchedRules': []},
            'Expect no match on the script test request on test extension without no static rules')

        extension.unload()

    # Regression test for bug 1921353: after a restart, updateStaticRules() of an add-on without
    # enabled rulesets rejected, and a ruleset enabled in the session before was not there.
    #
    # See also test_ext_dnr_dynamic_rules.py for the similar test with dynamic rules.
    def test_02_enable_disabled_static_rules_after_restart(self):
        extension = self.load_extension(**get_dnr_extension([{
            'id': 'ruleset_initially_disabled',
            'enabled': False,
            'path': 'ruleset_initially_disabled.json',
        }], {'ruleset_initially_disabled.json': [get_dnr_rule()]},
            id='dnr@initially-disabled', use_addon_manager='permanent'))
        extension.startup()
        extension.await_message('bgpage:ready')

        restart(self, extension)

        self.is_(update_static_rules(extension, {
            'rulesetId': 'ruleset_initially_disabled', 'enableRuleIds': [1234],
        }), [None], 'updateStaticRules() succeeded without error')

        # Now transition from zero rulesets to one (zero_to_one_rule).
        update_enabled_rulesets(extension, {'enableRulesetIds': ['ruleset_initially_disabled']})
        assert_get_enabled_rulesets(extension, ['ruleset_initially_disabled'])

        restart(self, extension)

        # Verify that the static rules are still enabled.
        assert_get_enabled_rulesets(extension, ['ruleset_initially_disabled'])

        # For full coverage, also verify the start with all static rules disabled.
        update_enabled_rulesets(extension, {'disableRulesetIds': ['ruleset_initially_disabled']})
        assert_get_enabled_rulesets(extension, [])

        restart(self, extension)
        assert_get_enabled_rulesets(extension, [])

        # Regression test for bug 2006233: an extension without enabled rules
        # should not prevent the read for extension2 (with rules).
        extension2 = self.load_extension(**get_dnr_extension(
            [{'id': 'my_ruleset', 'enabled': True, 'path': 'rules.json'}],
            {'rules.json': [get_dnr_rule()]},
            id='dnr@initially-enabled', use_addon_manager='permanent'))
        extension2.startup()
        extension2.await_message('bgpage:ready')
        # The browser restarted for extension2, and installed the first add-on again.
        extension.wakeup_background()
        extension.await_message('bgpage:ready')

        restart(self, extension, extension2)
        assert_get_enabled_rulesets(extension2, ['my_ruleset'])

        extension.unload()
        extension2.unload()

    def test_03_updateEnabledRuleset_id_validation(self):
        extension = self.load_extension(**get_dnr_extension([
            {'id': 'ruleset_1', 'enabled': True, 'path': 'ruleset_1.json'},
            {'id': 'ruleset_2', 'enabled': False, 'path': 'ruleset_2.json'},
        ], {'ruleset_1.json': RULESET1_DATA, 'ruleset_2.json': RULESET2_DATA}))
        extension.startup()
        extension.await_message('bgpage:ready')

        assert_get_enabled_rulesets(extension, ['ruleset_1'])

        for invalid_id in (
            # The following two are reserved for session and dynamic rules.
            '_session',
            '_dynamic',
            'ruleset_non_existing',
        ):
            results = update_enabled_rulesets(
                extension,
                {'disableRulesetIds': [invalid_id]},
                {'enableRulesetIds': [invalid_id]},
                {'disableRulesetIds': [invalid_id], 'enableRulesetIds': [invalid_id]},
                {
                    'disableRulesetIds': [invalid_id, 'ruleset_1'],
                    'enableRulesetIds': [invalid_id, 'ruleset_2'],
                })
            for result, where in zip(results, (
                    'in disableRulesetIds', 'in enableRulesetIds',
                    'in both enable/disableRulesetIds', 'along with valid ruleset ids')):
                error = (result or {}).get('rejectedWithErrorMessage', '')
                self.check(f'Invalid ruleset id: "{invalid_id}"' in error,
                           f'Got the expected rejection on invalid ruleset id "{invalid_id}" '
                           f'{where}: {error}')

        # Confirm that the expected rulesets didn't change neither.
        assert_get_enabled_rulesets(extension, ['ruleset_1'])

        # - List the same ruleset ids more than ones is expected to work and
        #   to be resulting in the same set of rules being enabled
        # - Disabling and Enabling the same ruleset id should result in the
        #   ruleset being enabled.
        self.is_(update_enabled_rulesets(extension, {
            'disableRulesetIds': ['ruleset_1', 'ruleset_1', 'ruleset_2', 'ruleset_2', 'ruleset_2'],
            'enableRulesetIds': ['ruleset_2', 'ruleset_2'],
        }), [None], 'Expect the updateEnabledRulesets to result successfully')

        assert_get_enabled_rulesets(extension, ['ruleset_2'])

        extension.unload()

    # An invalid rule doesn't keep the valid ones of its ruleset out.
    def test_04_tabId_conditions_invalid_in_static_rules(self):
        extension = self.load_extension(**get_dnr_extension([
            {'id': 'ruleset1_with_tabId_condition', 'enabled': True, 'path': 'ruleset1.json'},
            {'id': 'ruleset2_with_excludeTabId_condition', 'enabled': True, 'path': 'ruleset2.json'},
        ], {
            'ruleset1.json': [
                get_dnr_rule(id=1, condition={'tabIds': [1]}),
                get_dnr_rule(id=3, condition={'urlFilter': 'valid-ruleset1-rule'}),
            ],
            'ruleset2.json': [
                get_dnr_rule(id=2, condition={'excludedTabIds': [1]}),
                get_dnr_rule(id=3, condition={'urlFilter': 'valid-ruleset2-rule'}),
            ],
        }, id='tabId-invalid-in-session-rules@mochitest'))
        extension.startup()
        extension.await_message('bgpage:ready')
        assert_get_enabled_rulesets(
            extension, ['ruleset1_with_tabId_condition', 'ruleset2_with_excludeTabId_condition'])
        extension.unload()

    def test_05_dnr_all_rules_disabled_allowed(self):
        extension = self.load_extension(**get_dnr_extension(
            [{'id': 'ruleset1', 'enabled': True, 'path': 'ruleset1.json'}],
            {'ruleset1.json': [get_dnr_rule(id=3, condition={'urlFilter': 'valid-ruleset1-rule'})]},
            id='all-static-rulesets-disabled-allowed@mochitest', use_addon_manager='permanent'))
        extension.startup()
        extension.await_message('bgpage:ready')

        assert_get_enabled_rulesets(extension, ['ruleset1'])

        # Disable static ruleset1
        update_enabled_rulesets(extension, {'disableRulesetIds': ['ruleset1']})
        assert_get_enabled_rulesets(extension, [])

        # Verify that static ruleset1 is still disable after browser restart
        restart(self, extension)
        assert_get_enabled_rulesets(extension, [])

        extension.unload()
