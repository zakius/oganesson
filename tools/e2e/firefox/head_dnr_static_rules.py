"""Firefox's head_dnr_static_rules.js: an add-on whose background makes the
declarativeNetRequest calls that a test asks for, and the checks on them.

Firefox's add-ons there are installed ones. An unpacked add-on that is loaded
again is installed again, which drops what it changed in its static rulesets,
so a restart() keeps the profile's add-on.
"""

from extension_test_utils import JS

BACKGROUND_WITH_DNR_API_CALL_HANDLERS = JS('''function backgroundWithDNRAPICallHandlers() {
  browser.test.onMessage.addListener(async (msg, ...args) => {
    let result;
    switch (msg) {
      case "getEnabledRulesets":
        result = await browser.declarativeNetRequest.getEnabledRulesets();
        break;
      case "getAvailableStaticRuleCount":
        result =
          await browser.declarativeNetRequest.getAvailableStaticRuleCount();
        break;
      case "getDisabledRuleIds":
        result = await browser.declarativeNetRequest
          .getDisabledRuleIds(args[0])
          .catch(err => {
            return { rejectedWithErrorMessage: err.message };
          });
        break;
      case "testMatchOutcome":
        result = await browser.declarativeNetRequest
          .testMatchOutcome(...args)
          .catch(err =>
            browser.test.fail(
              `Unexpected rejection from testMatchOutcome call: ${err}`
            )
          );
        break;
      case "updateEnabledRulesets":
        // Run (one or more than one concurrently) updateEnabledRulesets calls
        // and report back the results.
        result = await Promise.all(
          args.map(arg => {
            return browser.declarativeNetRequest
              .updateEnabledRulesets(arg)
              .catch(err => {
                return { rejectedWithErrorMessage: err.message };
              });
          })
        );
        break;
      case "updateStaticRules":
        // Run (one or more than one concurrently) updateEnabledRulesets calls
        // and report back the results.
        result = await Promise.all(
          args.map(arg => {
            return browser.declarativeNetRequest
              .updateStaticRules(arg)
              .catch(err => {
                return { rejectedWithErrorMessage: err.message };
              });
          })
        );
        break;
      default:
        browser.test.fail(`Unexpected test message: ${msg}`);
        return;
    }

    browser.test.sendMessage(`${msg}:done`, result);
  });

  browser.test.sendMessage("bgpage:ready");
}''')


def get_dnr_extension(rule_resources=None, files=None, id='test-dnr-static-rules@test-extension',
                      version='1.0', use_addon_manager=None):
    """The arguments of load_extension(). With use_addon_manager='permanent',
    the add-on outlives a restart()."""
    manifest = {
        'manifest_version': 3,
        'version': version,
        'permissions': ['declarativeNetRequest', 'declarativeNetRequestFeedback'],
        # Needed to make sure the upgraded extension will have the same id.
        'browser_specific_settings': {'gecko': {'id': id}},
    }
    # Omit declarative_net_request if rule_resources isn't defined.
    if rule_resources:
        manifest['declarative_net_request'] = {'rule_resources': rule_resources}
    return {
        'background': BACKGROUND_WITH_DNR_API_CALL_HANDLERS,
        'manifest': manifest,
        'files': files,
        'use_addon_manager': use_addon_manager,
    }


def restart(test, *extensions):
    """The browser restarts, with the add-ons from the profile. Firefox then
    starts the background of an add-on that listens to no event; this browser
    doesn't, so the port does."""
    test.restart_from_profile()
    for extension in extensions:
        extension.wakeup_background()
        extension.await_message('bgpage:ready')


def call(extension, name, *args):
    """What the background got from the declarativeNetRequest function `name`."""
    extension.send_message(name, *args)
    return extension.await_message(f'{name}:done')


def assert_test_match_outcome(extension, test_request, expected, message=None):
    extension.test.is_(call(extension, 'testMatchOutcome', test_request), expected,
                       message or 'Got the expected matched rules from testMatchOutcome API call')


def assert_get_available_static_rule_count(extension, expected_count, message=None):
    extension.test.is_(call(extension, 'getAvailableStaticRuleCount'), expected_count,
                       message or 'Got the expected count value from '
                       'dnr.getAvailableStaticRuleCount API method')


def assert_get_enabled_rulesets(extension, expected_ruleset_ids):
    extension.test.is_(call(extension, 'getEnabledRulesets'), expected_ruleset_ids,
                       'Got the expected enabled ruleset ids from dnr.getEnabledRulesets API method')


def assert_get_disabled_rule_ids(extension, ruleset_id, expected_rule_ids):
    extension.test.is_(call(extension, 'getDisabledRuleIds', {'rulesetId': ruleset_id}),
                       expected_rule_ids, 'Got the expected disabled ruleset ids from '
                       f'dnr.getDisabledRuleIds API method call for {ruleset_id}')


def update_static_rules(extension, *call_args):
    return call(extension, 'updateStaticRules', *call_args)


def update_enabled_rulesets(extension, *call_args):
    return call(extension, 'updateEnabledRulesets', *call_args)
