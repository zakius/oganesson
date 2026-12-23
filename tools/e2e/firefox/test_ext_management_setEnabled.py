"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_management_setEnabled.js.

The add-on's code is Firefox's, as it is: it names itself by its Gecko ID.
"""

import json

from extension_test_utils import JS, FirefoxTest

TEST_ID = 'test_management_setenabled_self@tests.mozilla.com'


class ManagementSetEnabledTest(FirefoxTest):

    def test_setEnabled_on_self_rejects(self):
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': TEST_ID}},
                'permissions': ['management'],
            },
            background=JS('''async function background(TEST_ID) {
    let self = await browser.management.get(TEST_ID);
    browser.test.assertTrue(self.enabled, "addon is enabled");
    await browser.test.assertRejects(
      browser.management.setEnabled(TEST_ID, false),
      "setEnabled can only be used for themes or by addons installed by enterprise policy",
      "setEnabled should fail on self when not required by policy"
    );
    self = await browser.management.get(TEST_ID);
    browser.test.assertTrue(self.enabled, "addon is still enabled");
    browser.test.sendMessage("done");
  }''', json.dumps(TEST_ID)),
            use_addon_manager='temporary')

        extension.startup()
        extension.await_message('done')
        extension.unload()
