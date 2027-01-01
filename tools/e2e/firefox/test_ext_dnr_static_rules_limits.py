"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_dnr_static_rules_limits.js.

The test prefs lower Firefox's static rule and ruleset limits. Here
use Chromium's published limits. One difference stays: Firefox gives an add-on
only the guaranteed 30,000 static rules. This browser has 300,000 more that all
add-ons share, so a ruleset that Firefox refuses loads here, and
getAvailableStaticRuleCount() counts the shared ones too. The test checks how
the count changes instead. Load through DevTools to get an install error for a
manifest the browser refuses, then keep the installed add-on across the
restart.

Left out Gecko's ExtensionDNRStore contents, its schema and startup console
warnings, and its preference and telemetry setup."""

from extension_test_utils import FirefoxTest
from firefox.head_dnr import get_dnr_rule
from firefox.head_dnr_static_rules import (
    assert_get_available_static_rule_count, assert_get_enabled_rulesets, call,
    get_dnr_extension, restart, update_enabled_rulesets,
)

GUARANTEED = 30000
MAX_RULESETS = 100
MAX_ENABLED = 50


class DnrStaticRulesLimitsTest(FirefoxTest):

    def load_rules(self, rules, enabled, **options):
        resources = [{'id': name, 'path': f'{name}.json', 'enabled': name in enabled}
                     for name in rules]
        files = {f'{name}.json': data for name, data in rules.items()}
        extension = self.load_extension(**get_dnr_extension(resources, files, **options))
        extension.startup()
        extension.await_message('bgpage:ready')
        return extension

    def test_available_static_rules_count_and_limits(self):
        extension = self.load_rules({
            'ruleset_0': [get_dnr_rule(1), get_dnr_rule(2)],
            'ruleset_1': [get_dnr_rule(i + 1) for i in range(GUARANTEED)],
            'ruleset_disabled': [get_dnr_rule()],
            'ruleset_withInvalid': [get_dnr_rule(action={'type': 'invalid_action'}),
                                    get_dnr_rule(2, action={'type': 'allow'})],
            'ruleset_empty': [],
        }, ['ruleset_0', 'ruleset_1'], id='dnr-getAvailable-count-@mochitest')

        def update(enable=(), disable=()):
            result, = update_enabled_rulesets(extension, {
                'enableRulesetIds': list(enable), 'disableRulesetIds': list(disable)})
            self.is_(result, None, f'Enabling {enable}, disabling {disable}')

        page = self.browser.extension_background(extension.id)
        try:
            self.assertEqual(page.eval('''(() => {
                const dnr = browser.declarativeNetRequest;
                return [dnr.GUARANTEED_MINIMUM_STATIC_RULES, dnr.MAX_NUMBER_OF_STATIC_RULESETS,
                        dnr.MAX_NUMBER_OF_ENABLED_STATIC_RULESETS];
            })()'''), [GUARANTEED, MAX_RULESETS, MAX_ENABLED])
        finally:
            page.close()
        # Both enabled rulesets load: the rules over the guaranteed ones come
        # from those that all add-ons share.
        assert_get_enabled_rulesets(extension, ['ruleset_0', 'ruleset_1'])
        available = call(extension, 'getAvailableStaticRuleCount') + 2 + GUARANTEED
        self.assertGreaterEqual(available, GUARANTEED)
        update(disable=['ruleset_1'])
        assert_get_enabled_rulesets(extension, ['ruleset_0'])
        assert_get_available_static_rule_count(extension, available - 2)
        update(['ruleset_1'], ['ruleset_0'])
        assert_get_enabled_rulesets(extension, ['ruleset_1'])
        assert_get_available_static_rule_count(extension, available - GUARANTEED)
        update(['ruleset_empty'])
        assert_get_enabled_rulesets(extension, ['ruleset_1', 'ruleset_empty'])
        assert_get_available_static_rule_count(extension, available - GUARANTEED)
        update(['ruleset_withInvalid'], ['ruleset_1', 'ruleset_empty'])
        assert_get_enabled_rulesets(extension, ['ruleset_withInvalid'])
        assert_get_available_static_rule_count(extension, available - 1)
        extension.unload()

    def test_static_rulesets_limits(self):
        names = [f'ruleset_{i}' for i in range(MAX_RULESETS + 1)]
        extension = self.load_rules({name: [get_dnr_rule()] for name in names},
                                    names[:MAX_ENABLED + 1])
        enabled = names[:MAX_ENABLED]
        first, second = names[MAX_ENABLED:MAX_ENABLED + 2]
        assert_get_enabled_rulesets(extension, enabled)
        result, = update_enabled_rulesets(extension, {
            'disableRulesetIds': [names[0]], 'enableRulesetIds': [first, second]})
        self.assertIn('updatedEnabledRulesets request is exceeding MAX_NUMBER_OF_ENABLED_STATIC_RULESETS',
                      result['rejectedWithErrorMessage'])
        assert_get_enabled_rulesets(extension, enabled)
        update_enabled_rulesets(extension,
                                {'disableRulesetIds': [names[0]], 'enableRulesetIds': [first]},
                                {'disableRulesetIds': [first], 'enableRulesetIds': [second]})
        assert_get_enabled_rulesets(extension, enabled[1:] + [second])
        extension.permanent = True
        self.permanent.append(extension.folder)
        restart(self, extension)
        assert_get_enabled_rulesets(extension, enabled[1:] + [second])
        update_enabled_rulesets(extension, {'disableRulesetIds': [second]})
        assert_get_enabled_rulesets(extension, enabled[1:])
        extension.unload()
